import hashlib
import json
import threading
import uuid

import pytest
from sqlalchemy import select, func

from conftest import signup, login
from test_workflows import fast, ready, start, done, person, inference, until
from product.backend.models import Measurement, OdorSample, SystemLog
from product.backend.services.ai import MockAI


def change(c,p,s):
    return c.post('/api/v1/persons/'+p+'/reference',json={'sample_id':s})


def test_replace_query_preserves_raw_history_and_other_modes(ready,fast):
    p=person(ready)
    old=done(ready,start(ready,'ENROLLMENT',p['id'],'old'))['sample_id']
    new=done(ready,start(ready,'IDENTIFICATION',name='Tai_xacminh_01'))['sample_id']
    query=done(ready,start(ready,'IDENTIFICATION',name='Tai_xacminh_02'))['sample_id']
    with ready.app.state.sessions() as db:
        sample=db.get(OdorSample,new);original_hash=sample.raw_sha256
        raw=fast.data_root/sample.folder/'raw.csv';raw_bytes=raw.read_bytes()
        metadata=raw.with_name('metadata.json').read_bytes()
        measurement_id=sample.measurement_id
        # A reference in another mode must not be silently removed.
        other_measure=Measurement(owner_id=sample.owner_id,purpose='ENROLLMENT',person_id=p['id'],
            status='COMPLETED',config={},idempotency_key=str(uuid.uuid4()))
        db.add(other_measure);db.flush()
        other_mode=OdorSample(owner_id=sample.owner_id,measurement_id=other_measure.id,
            reference_person_id=p['id'],reference_status='REGISTERED',display_name='other mode',
            mode='HARDWARE',folder='unused',raw_sha256='f'*64,process_status='COMPLETE',finalized=True,qc={})
        db.add(other_mode);db.commit();other_id=other_mode.id
    options=ready.get('/api/v1/persons/'+p['id']+'/reference-options').json()
    assert {s['id'] for s in options['samples']}=={old,new,query}
    assert options['active_samples'][0]['id']==old
    result=change(ready,p['id'],new)
    assert result.status_code==200,result.text
    assert result.json()['replaced_sample_ids']==[old]
    assert change(ready,p['id'],new).json()['changed'] is False
    assert ready.get('/api/v1/samples/'+old).json()['reference_status']=='REVOKED'
    assert ready.get('/api/v1/samples/'+new).json()['reference_status']=='REGISTERED'
    assert inference(ready,new,'REFERENCE',p['id'])['status']=='SUCCEEDED'
    result=inference(ready,query,'VERIFICATION',p['id'])
    assert result['status']=='SUCCEEDED'
    assert [r['sample_id'] for r in result['payload']['reference_snapshot']]==[new]
    with ready.app.state.sessions() as db:
        sample=db.get(OdorSample,new)
        assert sample.qc['ai_ready'] and sample.raw_sha256==original_hash
        assert db.get(Measurement,measurement_id).purpose=='IDENTIFICATION'
        assert db.get(OdorSample,other_id).reference_status=='REGISTERED'
        assert db.scalar(select(func.count()).select_from(SystemLog).where(SystemLog.action=='PERSON_REFERENCE_CHANGED'))==1
    assert raw.read_bytes()==raw_bytes and raw.with_name('metadata.json').read_bytes()==metadata


def test_options_scope_and_block_other_person_and_account(ready):
    p=person(ready);other=person(ready)
    own=done(ready,start(ready,'ENROLLMENT',p['id'],'own'))['sample_id']
    wrong=done(ready,start(ready,'ENROLLMENT',other['id'],'wrong'))['sample_id']
    options=ready.get('/api/v1/persons/'+p['id']+'/reference-options?q=wrong').json()
    assert options['samples']==[]
    assert change(ready,p['id'],wrong).status_code==409
    signup(ready,'seconduser');ready.headers.update(login(ready,'seconduser'));second=person(ready)
    assert ready.get('/api/v1/persons/'+p['id']+'/reference-options').status_code==404
    assert change(ready,p['id'],own).status_code==404
    assert change(ready,second['id'],own).status_code==404


@pytest.mark.parametrize('damage',['incomplete','unfinalized','hash','metadata','consent'])
def test_bad_candidate_rejected_without_revoking_current_reference(ready,fast,damage):
    p=person(ready);old=done(ready,start(ready,'ENROLLMENT',p['id']))['sample_id']
    candidate=done(ready,start(ready))['sample_id']
    with ready.app.state.sessions() as db:
        s=db.get(OdorSample,candidate)
        if damage=='incomplete':s.process_status='ABORTED'
        elif damage=='unfinalized':s.finalized=False
        elif damage=='hash':s.raw_sha256='0'*64
        elif damage=='metadata':(fast.data_root/s.folder/'metadata.json').write_text('{}')
        else:
            from product.backend.models import Person
            db.get(Person,p['id']).consent=False
        db.commit()
    assert change(ready,p['id'],candidate).status_code==409
    assert ready.get('/api/v1/samples/'+old).json()['reference_status']=='REGISTERED'
    assert ready.get('/api/v1/samples/'+candidate).json()['reference_status']=='QUERY'


def test_completed_reference_job_cannot_restore_replaced_sample(ready):
    p=person(ready);old=done(ready,start(ready,'ENROLLMENT',p['id']))['sample_id']
    new=done(ready,start(ready))['sample_id']
    entered,release=threading.Event(),threading.Event()
    class HeldAI(MockAI):
        def prepare_reference(self,sample,person_id):
            entered.set();assert release.wait(5)
            return super().prepare_reference(sample,person_id)
    ready.app.state.ai.adapter=HeldAI()
    job=ready.post('/api/v1/samples/'+old+'/inferences',json={'task':'REFERENCE','target_person_id':p['id'],'idempotency_key':str(uuid.uuid4())}).json()
    try:
        assert entered.wait(3)
        assert change(ready,p['id'],new).status_code==200
    finally:release.set()
    result=until(lambda:(r if (r:=ready.get('/api/v1/inferences/'+job['id']).json())['status'] not in ('PENDING','RUNNING') else None))
    assert result['status']=='UNAVAILABLE'
    assert result['payload']['reason']=='REFERENCE_CHANGED_OR_REVOKED_DURING_JOB'
    assert ready.get('/api/v1/samples/'+old).json()['qc']['ai_ready'] is False


def test_reference_selection_requires_login_and_csrf(client):
    body={'sample_id':str(uuid.uuid4())};url='/api/v1/persons/'+str(uuid.uuid4())+'/reference'
    assert client.post(url,json=body).status_code==401
    signup(client);login(client)
    assert client.post(url,json=body).status_code==403


def test_admin_can_manage_profile_but_cannot_mix_account_samples(ready,fast):
    from product.backend.cli import bootstrap_admin
    p=person(ready);own=done(ready,start(ready))['sample_id']
    signup(ready,'seconduser');ready.headers.update(login(ready,'seconduser'))
    foreign=done(ready,start(ready))['sample_id']
    bootstrap_admin(fast,'adminref','Admin','admin-reference-password')
    ready.headers.update(login(ready,'adminref','admin-reference-password'))
    options=ready.get('/api/v1/persons/'+p['id']+'/reference-options').json()
    assert {s['id'] for s in options['samples']}=={own}
    assert change(ready,p['id'],foreign).status_code==404
    assert change(ready,p['id'],own).status_code==200
