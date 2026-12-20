"""J3 reference validation and read-only selection of labeled L2 candidates."""
import hashlib
import json
from pathlib import Path

from sqlalchemy import select

from ..models import DeviceSession, Measurement, OdorSample, Person

MAX_PER_PERSON = 4
MAX_PEOPLE = 30


def worker_sample(data):
    return {'folder':str(Path(data['raw_path']).parent),'sha':data['raw_sha256'],
            'trial':data['metadata']['trial_id']}


def match_references(db,ai,selection,query):
    session_id=selection['device_session']
    measurement=db.get(Measurement,query.measurement_id)
    if query.mode!='HARDWARE' or not measurement or measurement.session_id!=session_id:
        raise ValueError('Mẫu khác phiên J3')
    refs=[]
    for entry in selection['references']:
        s=db.get(OdorSample,entry['id']); person=db.get(Person,entry['person_id'])
        m=db.get(Measurement,s.measurement_id) if s else None
        if (not s or not person or not m or m.session_id!=session_id or s.owner_id!=query.owner_id
                or s.mode!='HARDWARE' or s.reference_status!='REGISTERED' or s.raw_sha256!=entry['sha256']
                or s.reference_person_id!=person.id or person.owner_id!=query.owner_id
                or person.status!='ACTIVE' or not person.consent):
            raise ValueError('Mẫu đăng ký J3 thay đổi')
        refs.append({**worker_sample(ai.sample_input(db,s)),'id':s.id,'person':person.id})
    if not 2<=len(refs)<=MAX_PEOPLE or len({r['person'] for r in refs})!=len(refs):
        raise ValueError('J3 cần ít nhất hai hồ sơ có mẫu chuẩn khác nhau')
    return refs


def candidate_rows(db,owner):
    query=(select(OdorSample,Measurement,Person,DeviceSession).select_from(OdorSample).join(Measurement,Measurement.id==OdorSample.measurement_id)
           .join(Person,Person.id==Measurement.person_id)
           .join(DeviceSession,DeviceSession.id==Measurement.session_id)
           .where(OdorSample.owner_id==owner,Measurement.owner_id==owner,Person.owner_id==owner,
                  OdorSample.mode=='HARDWARE',OdorSample.finalized.is_(True),
                  OdorSample.process_status=='COMPLETE',OdorSample.reference_status!='REVOKED',
                  Person.status=='ACTIVE',Person.consent.is_(True),Measurement.status=='COMPLETED',
                  Measurement.purpose=='ENROLLMENT')
           .order_by(DeviceSession.created_at.desc(),Measurement.created_at.desc(),OdorSample.id))
    return [(s,m,p,ds) for s,m,p,ds in db.execute(query)
            if s.reference_person_id in (None,p.id)
            and (s.reference_status=='REGISTERED' or m.config.get('j3_candidate') is True)]


def catalog(db,owner):
    sessions={}
    for s,_,p,ds in candidate_rows(db,owner):
        item=sessions.setdefault(ds.id,{'id':ds.id,'created_at':ds.created_at,'people':{}})
        item['people'].setdefault(p.id,{'id':p.id,'name':p.display_name,'samples':[]})['samples'].append(
            {'id':s.id,'name':s.display_name,'registered':s.reference_status=='REGISTERED'})
    return [{**item,'people':list(item['people'].values())} for item in sessions.values()
            if len(item['people'])>=2]


def l2_inputs(db,ai,owner,session_id,chosen):
    if not 2<=len(chosen)<=MAX_PEOPLE:
        raise ValueError('L2 cần ít nhất hai hồ sơ trong cùng phiên')
    allowed={s.id:(s,p) for s,m,p,_ in candidate_rows(db,owner) if m.session_id==session_id}
    banks={}; entries={}; by_trial={}
    for person,ids in sorted(chosen.items()):
        if not 1<=len(ids)<=MAX_PER_PERSON or len(set(ids))!=len(ids):
            raise ValueError('Chọn từ một đến bốn ứng viên khác nhau cho mỗi hồ sơ')
        banks[person]=[]
        for sid in ids:
            row=allowed.get(sid)
            if not row or row[1].id!=person:
                raise ValueError('Ứng viên không đúng hồ sơ, phiên hoặc quyền sử dụng')
            s,p=row
            data=ai.sample_input(db,s)
            item=worker_sample(data)
            banks[person].append(item)
            by_trial[item['trial']]=sid
            entries[sid]={'sample_id':sid,'sample_name':s.display_name,'person_name':p.display_name,
                          'person_id':p.id,'sha':item['sha'],'registered':s.reference_status=='REGISTERED',
                          'metadata':hashlib.sha256(json.dumps(data['metadata'],sort_keys=True).encode()).hexdigest()}
    roster=sorted((s.id,s.reference_person_id,s.raw_sha256) for s in ai.registry.gallery(db,owner,'HARDWARE')
                  if s.reference_person_id in chosen)
    return banks,entries,by_trial,roster


def proposal_digest(inputs, result, scope):
    _,entries,_,roster=inputs
    return hashlib.sha256(json.dumps([scope,entries,roster,result],sort_keys=True,allow_nan=False).encode()).hexdigest()
