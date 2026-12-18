from dataclasses import replace
import json
from pathlib import Path
import secrets
import shutil
import hashlib
import subprocess
import sys
import sqlite3
import time
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from product.backend.cli import bootstrap_admin
from product.backend.config import Settings
from product.backend.database import migrate
from product.backend.models import InferenceResult, Measurement, OdorSample, Person, User


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT.parent/'ROBONOSE_PRODUCT_MODEL_EXTENSION_PI_20261218/models/dsrm_v2/demo'
ORIGIN = 'http://127.0.0.1:18128'
TIMINGS={'baseline_s':60,'wait_prepare_s':30,'wait_stabilize_s':60,'exposure_s':120,'recovery_s':60,
         'simulation_speed':1,'collection_protocol_version':'product_auto_60_90_120_60.v1'}


@pytest.fixture
def staging(tmp_path,monkeypatch):
    monkeypatch.setenv('ROBONOSE_PRODUCT_CONFIG',str(ROOT/'configs/product.pi.example.json'))
    from product.backend.main import create_app
    settings=replace(Settings(),database_path=tmp_path/'test.sqlite3',data_root=tmp_path/'data',
                     log_path=tmp_path/'api.log',backup_root=tmp_path/'backup',
                     allowed_origins=(ORIGIN,),ai_adapter='mock',ai_timeout_s=40,
                     model_extension_root=ROOT/'runtime/model-extension')
    migrate(settings.database_path)
    password=secrets.token_urlsafe(24)
    bootstrap_admin(settings,'model_admin','Temporary admin',password)
    def headers(client,user):
        login=client.post('/api/v1/auth/login',json={'username':user,'password':password})
        assert login.status_code==200
        return {'X-CSRF-Token':login.json()['csrf_token']}
    app=create_app(settings)
    with TestClient(app,base_url=ORIGIN,headers={'Origin':ORIGIN}) as admin:
        user=TestClient(app,base_url=ORIGIN,headers={'Origin':ORIGIN})
        for name in ['fixture_user','other_user']:
            response=admin.post('/api/v1/auth/register',json={'username':name,'password':password,'display_name':name})
            assert response.status_code==201
        yield settings,app,admin,user,headers(admin,'model_admin'),headers(user,'fixture_user')


def samples(settings,app,names=('A','B','C','query_04','query_05','query_06','query_07')):
    assert FIXTURES.is_dir()
    result={}
    with app.state.sessions() as db:
        owner=db.scalar(select(User).where(User.username=='fixture_user'))
        for name in names:
            source=FIXTURES/name
            target=settings.data_root/name
            shutil.copytree(source,target)
            metadata=json.loads((target/'metadata.json').read_bytes())
            # DB fixture represents a finalized import; sensor bytes stay original.
            (target/'metadata.json').write_text(json.dumps({**metadata,'export_finalized':True}))
            person=Person(owner_id=owner.id,display_name='Fixture '+name,code=name,consent=True) if name in 'ABC' else None
            if person:
                db.add(person);db.flush()
            m=Measurement(owner_id=owner.id,idempotency_key=uuid.uuid4().hex,purpose='MAINTENANCE',
                          status='COMPLETED',trial_uuid=metadata['trial_id'],config=TIMINGS)
            db.add(m);db.flush()
            sample=OdorSample(owner_id=owner.id,measurement_id=m.id,display_name=name,
                              mode='SIMULATED',folder=name,raw_sha256=metadata['raw_sha256'],
                              process_status='COMPLETE',finalized=True,
                              reference_status='REGISTERED' if person else 'QUERY',
                              reference_person_id=person.id if person else None)
            db.add(sample);db.flush()
            result[name]=sample.id
        db.commit()
        return owner.id,result


def wait(user,id):
    for _ in range(150):
        response=user.get('/api/v1/inferences/'+id)
        assert response.status_code==200
        data=response.json()
        if data['status'] not in ('RUNNING','PENDING'):
            return data
        time.sleep(.2)
    pytest.fail('AI job timed out')


def test_current_choices_and_history(staging):
    settings,app,admin,user,ah,uh=staging
    owner,ids=samples(settings,app,('A','B','query_04'))
    with app.state.sessions() as db:
        sample=db.get(OdorSample,ids['query_04'])
        measurement=db.get(Measurement,sample.measurement_id)
        measurement.config={**measurement.config,'recovery_s':30,
                            'collection_protocol_version':'product_auto_60_90_120_30.v1'}
        db.commit()
    assert user.get('/api/v1/admin/model-policy').status_code==403
    opts=user.get('/api/v1/models/options?task=IDENTIFICATION').json()
    assert opts['default']=='gallery'
    assert [x['key'] for x in opts['options'] if x['ready']]==['gallery','f2']
    opts=user.get('/api/v1/models/options?task=COFFEE').json()
    assert opts['default']=='v6a'
    assert [x['key'] for x in opts['options'] if x['ready']]==['v6a']
    assert admin.get('/api/v1/admin/model-profile').status_code==404
    assert admin.post('/api/v1/admin/model-policy',json={'task':'IDENTIFICATION','default':'session2'},headers=ah).status_code==422
    endpoint='/api/v1/samples/'+ids['query_04']+'/inferences'
    for retired in ('fixed','session','session2'):
        reply=user.post(endpoint,json={'task':'IDENTIFICATION','model_key':retired,
                       'idempotency_key':uuid.uuid4().hex},headers=uh)
        assert reply.status_code==409,reply.text
    with app.state.sessions() as db:
        history=InferenceResult(sample_id=ids['query_04'],requested_by=owner,task='IDENTIFICATION',status='SUCCEEDED',
                                idempotency_key=uuid.uuid4().hex,request_config={'model_key':'session2'},
                                payload={'decision':'UNKNOWN'})
        db.add(history)
        db.commit()
        historic_id=history.id
    assert user.get('/api/v1/inferences/'+historic_id).json()['payload']['decision']=='UNKNOWN'
    retry=user.post(endpoint,json={'task':'IDENTIFICATION','retry_job_id':historic_id,
                                  'idempotency_key':uuid.uuid4().hex},headers=uh)
    assert retry.status_code==409,retry.text
    for model in ('gallery','f2'):
        request={'task':'IDENTIFICATION','model_key':model,'idempotency_key':uuid.uuid4().hex}
        created=user.post(endpoint,json=request,headers=uh)
        assert created.status_code==202,created.text
        result=wait(user,created.json()['id'])
        assert result['status']=='SUCCEEDED' and result['payload']['decision']=='RANKED_ONLY',result
        assert len(result['payload']['candidates'])==2
        assert user.post(endpoint,json=request,headers=uh).json()['id']==result['id']
        assert user.post(endpoint,json={**request,'model_key':'f2' if model=='gallery' else 'gallery'},headers=uh).status_code==409


def test_capture_selection_and_additive_schema(staging):
    settings,app,admin,user,ah,uh=staging
    request={'purpose':'IDENTIFICATION','model_key':'f2','idempotency_key':uuid.uuid4().hex}
    response=user.post('/api/v1/measurements',json=request,headers=uh)
    assert response.status_code==202,response.text
    assert response.json()['config']['model_selection']['model_key']=='f2'
    assert response.json()['config']['recovery_s']==30
    assert response.json()['config']['collection_protocol_version']=='product_auto_60_90_120_30.v1'
    assert user.post('/api/v1/measurements',json={**request,'model_key':'gallery'},headers=uh).status_code==409
    assert user.post('/api/v1/device/actions',json={'action':'close'},headers=uh).status_code==200
    with sqlite3.connect(settings.database_path) as conn:
        assert conn.execute('select version_num from alembic_version').fetchone()[0]=='0003_model_selection'
        assert conn.execute("SELECT dflt_value FROM pragma_table_info('inference_results') WHERE name='request_config'").fetchone()


def test_auto_job_uses_saved_capture_policy(staging):
    settings,app,admin,user,ah,uh=staging
    owner,ids=samples(settings,app,('A','B','query_04'))
    assert admin.post('/api/v1/admin/model-policy',json=dict(task='IDENTIFICATION',default='f2'),headers=ah).status_code==200
    with app.state.sessions() as db:
        sample=db.get(OdorSample,ids['query_04'])
        selection=app.state.ai.registry.snapshot(db,owner,'IDENTIFICATION')
        m=db.get(Measurement,sample.measurement_id)
        m.purpose='IDENTIFICATION'
        m.config={**m.config,'user_workflow_version':'simple_user.v1','model_selection':selection}
        db.commit()
    assert admin.post('/api/v1/admin/model-policy',json=dict(task='IDENTIFICATION',default='gallery'),headers=ah).status_code==200
    endpoint='/api/v1/samples/'+ids['query_04']+'/inferences'
    for _ in range(65):
        jobs=user.get(endpoint).json()
        if jobs:
            break
        time.sleep(.2)
    assert jobs and len(jobs)==1
    result=wait(user,jobs[0]['id'])
    assert result['request_config']['model_key']=='f2'
    assert result['payload']['score_type']=='dsrm_f2_negative_rms'


def test_default_coffee_uses_v6a_and_saves_result(staging):
    settings,app,admin,user,ah,uh=staging
    folder=settings.data_root/'coffee_demo'
    folder.mkdir(parents=True)
    raw=folder/'raw.csv'
    source=FIXTURES.parent.parent/'coffee_top3'
    script="""import csv,sys
from coffee.test_predict import FixedModelTests
rows=FixedModelTests().make_rows()
with open(sys.argv[1],'w',newline='') as f:
 writer=csv.DictWriter(f,fieldnames=list(rows[0]))
 writer.writeheader()
 writer.writerows(rows)
"""
    subprocess.run([sys.executable,'-c',script,str(raw)],cwd=source,check=True)
    trial_id=str(uuid.uuid4())
    digest=hashlib.sha256(raw.read_bytes()).hexdigest()
    (folder/'metadata.json').write_text(json.dumps({'export_finalized':True,'trial_id':trial_id,'raw_sha256':digest}))
    with app.state.sessions() as db:
        owner=db.scalar(select(User).where(User.username=='fixture_user'))
        measurement=Measurement(owner_id=owner.id,idempotency_key=uuid.uuid4().hex,purpose='MAINTENANCE',
                                status='COMPLETED',trial_uuid=trial_id,config={**TIMINGS,'recovery_s':30,
                                'collection_protocol_version':'product_auto_60_90_120_30.v1'})
        db.add(measurement)
        db.flush()
        sample=OdorSample(owner_id=owner.id,measurement_id=measurement.id,display_name='coffee demo',mode='SIMULATED',
                          folder=folder.name,raw_sha256=digest,process_status='COMPLETE',finalized=True,
                          reference_status='QUERY')
        db.add(sample)
        db.commit()
        identifier=sample.id
    endpoint='/api/v1/samples/'+identifier+'/inferences'
    assert user.post(endpoint,json={'task':'COFFEE','model_key':'legacy','idempotency_key':uuid.uuid4().hex},headers=uh).status_code==409
    reply=user.post(endpoint,json={'task':'COFFEE','idempotency_key':uuid.uuid4().hex},headers=uh)
    assert reply.status_code==202,reply.text
    result=wait(user,reply.json()['id'])
    assert result['status']=='SUCCEEDED',result
    assert result['request_config']['model_key']=='v6a'
    assert result['payload']['decision']=='NOT_DETECTED'
