"""Owner-scoped J3 references kept apart from the ordinary Product gallery."""
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from ..models import Measurement, OdorSample, Person, Setting, User

KEY = 'j3'
MAX_PER_PERSON = 4


def people(db, owner):
    return list(db.scalars(select(Person).where(
        Person.owner_id == owner, Person.status == 'ACTIVE', Person.consent.is_(True)
    ).order_by(Person.id)))


def candidate(sample, measurement):
    return (sample and measurement and sample.finalized and sample.mode == 'HARDWARE'
            and sample.process_status == 'COMPLETE' and measurement.status == 'COMPLETED'
            and measurement.purpose == 'ENROLLMENT' and measurement.owner_id == sample.owner_id
            and sample.reference_status != 'REVOKED'
            and sample.reference_person_id in (None,measurement.person_id)
            and (measurement.config.get('j3_candidate') is True
                 or (sample.reference_status == 'REGISTERED' and sample.reference_person_id == measurement.person_id)))


def candidates(db, owner, session_id, cohort):
    result = {person.id: [] for person in cohort}
    query = select(OdorSample, Measurement).join(Measurement).where(
        OdorSample.owner_id == owner, OdorSample.mode == 'HARDWARE',
        OdorSample.finalized.is_(True), OdorSample.process_status == 'COMPLETE',
        Measurement.session_id == session_id, Measurement.person_id.in_(result),
        Measurement.purpose == 'ENROLLMENT'
    ).order_by(Measurement.created_at, Measurement.id)
    for sample, m in db.execute(query):
        if candidate(sample, m):
            result[m.person_id].append({'id': sample.id, 'name': sample.display_name})
    return result


def profile_key(owner):
    return 'j3_profile:' + owner


def current(db, owner):
    row = db.get(Setting, profile_key(owner))
    return json.loads(row.value) if row else None


def check(db, owner, profile_id):
    account = db.get(User, owner)
    profile = current(db, owner)
    if not account or account.status != 'ACTIVE' or not profile or profile['id'] != profile_id:
        raise ValueError('Bộ chuẩn J3 đã thay đổi hoặc chưa được duyệt')
    if [p.id for p in people(db, owner)] != profile['people']:
        raise ValueError('J3 cần đúng ba hồ sơ đã đồng ý lúc duyệt')
    for item in profile['entries']:
        sample = db.get(OdorSample, item['id'])
        m = db.get(Measurement, sample.measurement_id) if sample else None
        if (not candidate(sample,m) or sample.owner_id != owner or sample.raw_sha256 != item['sha']
                or m.person_id != item['person'] or m.session_id != profile['device_session']):
            raise ValueError('Mẫu chuẩn J3 đã thay đổi hoặc bị thu hồi')
    return profile


def validate_inputs(db, ai, profile):
    for item in profile['entries']:
        s = db.get(OdorSample,item['id'])
        data = ai.sample_input(db,s)
        if metadata_hash(data) != item['metadata_hash']:
            raise ValueError('Metadata mẫu chuẩn J3 đã thay đổi')


def metadata_hash(data):
    return hashlib.sha256(json.dumps(data['metadata'],sort_keys=True,allow_nan=False).encode()).hexdigest()


def worker_sample(data):
    return {'folder':str(Path(data['raw_path']).parent),'sha':data['raw_sha256'],
            'trial':data['metadata']['trial_id']}


def enrollment(db, ai, owner, session_id, chosen):
    cohort = people(db, owner)
    groups = candidates(db, owner, session_id, cohort)
    if len(cohort) != 3 or set(chosen) != set(groups):
        raise ValueError('J3 cần đúng ba hồ sơ đang hoạt động và đã đồng ý')
    entries=[]; banks={}
    for person, allowed in groups.items():
        ids=chosen[person]
        if not 1<=len(ids)<=MAX_PER_PERSON or len(set(ids))!=len(ids) or not set(ids)<= {r['id'] for r in allowed}:
            raise ValueError('Chọn từ một đến bốn mẫu hợp lệ mỗi hồ sơ trong phiên hiện tại')
        banks[person]=[]
        for sid in ids:
            s=db.get(OdorSample,sid)
            data=ai.sample_input(db,s)
            banks[person].append(worker_sample(data))
            entries.append({'id':sid,'sha':s.raw_sha256,'person':person,'metadata_hash':metadata_hash(data)})
    result=ai.registry.worker(KEY,{'operation':'enroll','banks':banks})
    if 'record' not in result:
        raise ValueError(result.get('message','Không chuẩn bị được bộ chuẩn J3'))
    by_trial={item['trial']:sid for person in chosen for item,sid in zip(banks[person],chosen[person])}
    return {'id':str(uuid4()),'device_session':session_id,'people':[p.id for p in cohort],
            'entries':entries,'selected':{person:{**info,'sample_id':by_trial[info['trial_id']]}
                                        for person,info in result['record']['body']['selected'].items()},
            'record':result['record']}
