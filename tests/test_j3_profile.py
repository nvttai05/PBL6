"""Synthetic CSV for J3 and L2. This does not start the station or use real data."""
import csv
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from product.backend.models import DeviceSession, Measurement, OdorSample, Person, User

from test_model_selection import staging, wait


def add_sample(db,settings,owner,person,session,name,order,strength,registered=False,boot='boot'):
    ident=name+'-id'
    folder=settings.data_root/name
    folder.mkdir(parents=True)
    start=order*300
    rows=[]
    for i in range(180):
        phase='BASELINE' if i<60 else 'EXPOSURE'
        row=dict(phase=phase,mono_s=start+i+(90 if i>=60 else 0),session_id=session,trial_id=ident,
                 boot_id=boot,mode='HARDWARE',air_path_commanded='SAMPLE',pump_pwm_pct=80,
                 profile_id='s3_bringup_300_100_t2h2p4.v1',bme688_status='OK',bme688_fresh=True,bme688_valid=True,
                 gas_valid=True,heater_stable=True,new_data=True)
        response=0 if i<60 else strength*(1-math.exp(-(i-59)/25))
        for n,c in enumerate(('tgs2602','mq3_1','mq135_2','mq3_2')):
            v=1+math.sin(i+n+order)*.0001+response*.001*((-1)**n)
            row.update({c+'_voltage_v':v,c+'_adc_count':round(v/.0001875),c+'_status':'OK',
                        c+'_fresh':True,c+'_valid':True})
        row['gas_resistance_ohm']=100_000+i/10+response*30
        rows.append(row)
    with (folder/'raw.csv').open('w') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
    (folder/'metadata.json').write_text(json.dumps(dict(schema='robonose.dataset.v1',status='COMPLETE',
        mode='HARDWARE',export_finalized=True,rows=len(rows),session_id=session,
        trial_id=ident,started_mono_s=start,finished_mono_s=start+299)))
    m=Measurement(owner_id=owner,person_id=person,session_id=session,idempotency_key=ident,
                  purpose='ENROLLMENT' if person else 'IDENTIFICATION',status='COMPLETED',trial_uuid=ident,
                  config={'collection_protocol_version':'product_auto_60_90_120_30.v1','j3_candidate':bool(person)})
    db.add(m);db.flush()
    s=OdorSample(owner_id=owner,measurement_id=m.id,display_name=name,mode='HARDWARE',
                 folder=name,raw_sha256=hashlib.sha256((folder/'raw.csv').read_bytes()).hexdigest(),
                 process_status='COMPLETE',finalized=True,
                 reference_status='REGISTERED' if registered else 'QUERY',
                 reference_person_id=person if registered else None)
    db.add(s);db.flush()
    return s.id


def test_l2_preview_apply_and_two_person_j3_with_no_admin_approval(staging,monkeypatch):
    settings,app,admin,user,admin_csrf,csrf=staging
    # TestClient starts the simulation app. Only endpoint/registry scope is made
    # to represent hardware exports; no station action or serial open is used.
    monkeypatch.setattr(app.state.ai.registry,'mode','HARDWARE')
    monkeypatch.setattr(app.state,'settings',SimpleNamespace(mode='hardware'))
    with app.state.sessions() as db:
        owner=db.scalar(select(User.id).where(User.username=='fixture_user'))
        a=Person(owner_id=owner,display_name='A',code='J3-A',consent=True)
        b=Person(owner_id=owner,display_name='B',code='J3-B',consent=True)
        db.add_all([a,b,DeviceSession(id='s1',mode='HARDWARE',path='s1',status='CLOSED'),
                    DeviceSession(id='s2',mode='HARDWARE',path='s2',status='CLOSED')]);db.flush()
        aid,bid=a.id,b.id
        a1=add_sample(db,settings,owner,aid,'s1','a1',0,4,True)
        b1=add_sample(db,settings,owner,bid,'s1','b1',1,-6,True)
        a2=add_sample(db,settings,owner,aid,'s1','a2',2,40)
        b2=add_sample(db,settings,owner,bid,'s1','b2',3,-40)
        query=add_sample(db,settings,owner,None,'s1','query',4,34)
        early=add_sample(db,settings,owner,None,'s1','early',0,27)
        reset=add_sample(db,settings,owner,None,'s1','reset',5,38,boot='different')
        foreign=add_sample(db,settings,owner,None,'s2','other-session',6,38)
        db.commit()
    url=f'/api/v1/persons/{aid}/reference-l2'
    catalog=user.get(url)
    assert catalog.status_code==200,catalog.text
    assert len(catalog.json()['sessions'][0]['people'])==2
    args={'session_id':'s1','samples':{aid:[a2],bid:[b2]}}
    preview=user.post(url,json=args,headers=csrf)
    assert preview.status_code==200,preview.text
    assert {r['sample_id'] for r in preview.json()['selected']}=={a2,b2}
    with app.state.sessions() as db:
        assert db.get(OdorSample,a1).reference_status=='REGISTERED'
        assert db.get(OdorSample,a2).reference_status=='QUERY'
    assert user.post(url,json={**args,'preview':'0'*64},headers=csrf).status_code==409
    assert user.post(url,json={**args,'preview':preview.json()['preview']},headers=csrf).json()['applied']
    with app.state.sessions() as db:
        assert {r.id for r in app.state.ai.registry.gallery(db,owner,'HARDWARE')}=={a2,b2}
    choices=user.get('/api/v1/models/options?task=IDENTIFICATION').json()
    assert next(o for o in choices['options'] if o['key']=='j3')['ready']
    for index,sample in enumerate((query,early,reset,foreign,a2)):
        body={'task':'IDENTIFICATION','model_key':'j3','idempotency_key':f'j3-fixture-{index}'}
        reply=user.post('/api/v1/samples/'+sample+'/inferences',json=body,headers=csrf)
        if sample in (foreign,a2):
            assert reply.status_code==409,reply.text
        else:
            assert reply.status_code==202,reply.text
            result=wait(user,reply.json()['id'])
            if sample==query:
                assert result['status']=='SUCCEEDED',result
                assert result['payload']['winner_person_id']==aid
                assert len(result['payload']['j3']['pairs'])==1
            else:
                assert result['status']=='UNAVAILABLE',result
