import csv
from dataclasses import replace
import hashlib
import json
import time
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from conftest import signup, login
from product.backend.adapters.hardware import HardwareAdapter
from product.backend.database import migrate
from product.backend.main import create_app
from product.backend.models import Measurement, OdorSample, User


def until(fn, timeout=12):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        value=fn()
        if value:return value
        time.sleep(.04)
    raise AssertionError('Condition timeout')


@pytest.fixture
def fast(settings):
    return replace(settings,baseline_s=2,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=2,recovery_s=2,simulation_speed=4,ai_adapter='mock')


@pytest.fixture
def ready(fast):
    migrate(fast.database_path)
    with TestClient(create_app(fast)) as c:
        signup(c);c.headers.update(login(c));yield c


def start(c,purpose='IDENTIFICATION',person=None,name='',key=None):
    r=c.post('/api/v1/measurements',json={'purpose':purpose,'person_id':person,'name':name,'idempotency_key':key or str(uuid.uuid4())})
    assert r.status_code==202,r.text
    return r.json()


def done(c,m):
    def poll():
        row=c.get('/api/v1/measurements/'+m['id']).json()
        return row if row['status'] not in ('CREATED','CAPTURING','FINALIZING','PENDING_SYNC') else None
    return until(poll)


def person(c):
    r=c.post('/api/v1/persons',json={'display_name':'Nguyễn An','consent':True})
    assert r.status_code==201,r.text
    return r.json()


def inference(c,sample,task,target=None):
    r=c.post(f'/api/v1/samples/{sample}/inferences',json={'task':task,'target_person_id':target,'idempotency_key':str(uuid.uuid4())})
    assert r.status_code==202,r.text
    return until(lambda:(row if (row:=c.get('/api/v1/inferences/'+r.json()['id']).json())['status'] not in ('PENDING','RUNNING') else None))


@pytest.mark.parametrize('mode',['simulation','emulation'])
def test_adapter_lifecycle_actual_core_and_safe_close(settings,mode):
    adapter=HardwareAdapter(replace(settings,mode=mode))
    try:
        adapter.open(dict(baseline_s=1,exposure_s=1,recovery_s=1))
        assert adapter.snapshot()['pump_pwm_pct']==80
        assert adapter.command('start','BASELINE')['trial']['trial_id']
        adapter.wait(lambda s:s['phase']=='WAIT_EXPOSURE')
        assert adapter.snapshot()['valve_energized']
        adapter.command('abort','WAIT_NAME')
        assert not adapter.snapshot()['valve_energized']
        adapter.command('name Adapter_test','WAIT_NAME');adapter.command('next','MONITOR')
        assert adapter.snapshot()['pump_pwm_pct']==80
    finally:
        state=adapter.close()
        assert state['pump_pwm_pct']==0


def test_register_two_references_query_reuse_all_ai_and_raw_integrity(ready,fast):
    p=person(ready)
    references=[]
    for name in ('Lan dau','Lan thu hai'):
        m=done(ready,start(ready,'ENROLLMENT',p['id'],name))
        assert m['status']=='COMPLETED',m
        references.append(m['sample_id'])
    q=done(ready,start(ready))
    assert q['status']=='COMPLETED',q
    s=ready.get('/api/v1/samples/'+q['sample_id']).json()
    assert s['display_name'].startswith('sample3_') and s['reference_status']=='QUERY'
    assert len(ready.get('/api/v1/samples?status=REGISTERED').json())==2
    for task,target in [('REFERENCE',p['id']),('VERIFICATION',p['id']),('IDENTIFICATION',None),('COFFEE',None)]:
        result=inference(ready,references[0] if task=='REFERENCE' else s['id'],task,target)
        assert result['status']=='SUCCEEDED',result
        assert result['synthetic'] and result['payload']['model_version'].startswith('MOCK')
    repeat=inference(ready,s['id'],'VERIFICATION',p['id']);assert repeat['status']=='SUCCEEDED'
    assert ready.app.state.station.state=='READY'
    with ready.app.state.sessions() as db:
        row=db.get(OdorSample,s['id']);folder=fast.data_root/row.folder
    raw=(folder/'raw.csv').read_bytes();assert hashlib.sha256(raw).hexdigest()==s['raw_sha256']
    rows=list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
    assert any(r['phase']=='WAIT_EXPOSURE' for r in rows)
    assert all(r['pump_pwm_pct']=='80' for r in rows)
    before=hashlib.sha256(raw).hexdigest()
    assert ready.patch('/api/v1/samples/'+s['id'],json={'display_name':'Tên mới'}).status_code==200
    assert hashlib.sha256((folder/'raw.csv').read_bytes()).hexdigest()==before


@pytest.mark.parametrize('phase',['BASELINE','WAIT_EXPOSURE','EXPOSURE','RECOVERY'])
def test_cancel_keeps_raw_never_active_reference(ready,phase):
    p=person(ready);m=start(ready,'ENROLLMENT',p['id'])
    until(lambda:ready.app.state.station.snapshot()['phase']==phase)
    assert ready.post('/api/v1/measurements/'+m['id']+'/cancel',json={}).status_code==202
    row=done(ready,m);assert row['status']=='CANCELLED',row
    s=ready.get('/api/v1/samples/'+row['sample_id']).json()
    assert s['process_status']=='ABORTED' and s['reference_status']!='REGISTERED'
    assert ready.app.state.station.snapshot()['pump_pwm_pct']==80


def test_idempotency_busy_and_cross_owner(ready):
    p=person(ready);key=str(uuid.uuid4());m=start(ready,'ENROLLMENT',p['id'],key=key)
    assert start(ready,'ENROLLMENT',p['id'],key=key)['id']==m['id']
    assert ready.post('/api/v1/measurements',json={'purpose':'COFFEE','idempotency_key':str(uuid.uuid4())}).status_code==409
    signup(ready,'seconduser');ready.headers.update(login(ready,'seconduser'))
    assert ready.get('/api/v1/measurements/'+m['id']).status_code==404
    assert ready.post('/api/v1/measurements/'+m['id']+'/cancel',json={}).status_code==404
    assert ready.get('/api/v1/persons').json()==[]
    assert ready.post('/api/v1/measurements',json={'purpose':'COFFEE','idempotency_key':str(uuid.uuid4())}).status_code==409


def test_fault_latches_off_without_reference(ready):
    m=start(ready);until(lambda:ready.app.state.station.snapshot()['phase']=='BASELINE')
    ready.app.state.station.gateway.simulate_fault()
    row=done(ready,m);assert row['status']=='FAILED'
    until(lambda:ready.app.state.station.state=='FAULT')
    assert ready.app.state.station.gateway.snapshot()['pump_pwm_pct']==0
    assert ready.post('/api/v1/measurements',json={'purpose':'COFFEE','idempotency_key':str(uuid.uuid4())}).status_code==409


def test_default_timeline_is_330_seconds(settings):
    assert sum((settings.baseline_s,settings.wait_prepare_s,settings.wait_stabilize_s,settings.exposure_s,settings.recovery_s))==330


def test_default_protocol_full_330_virtual_seconds(settings):
    cfg=replace(settings,simulation_speed=20)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));m=start(c)
        row=until(lambda:(r if (r:=c.get('/api/v1/measurements/'+m['id']).json())['status']=='COMPLETED' else None),timeout=24)
        with c.app.state.sessions() as db:
            s=db.get(OdorSample,row['sample_id']);folder=cfg.data_root/s.folder
        meta=json.loads((folder/'metadata.json').read_text(encoding='utf-8'))
        intervals={i['phase']:i for i in meta['intervals']}
        for phase,duration in [('BASELINE',60),('WAIT_EXPOSURE',90),('EXPOSURE',120),('RECOVERY',60)]:
            i=intervals[phase];assert i['end_mono_s']-i['start_mono_s']>=duration-.01
        rows=list(csv.DictReader((folder/'raw.csv').open(encoding='utf-8',newline='')))
        wait=[r for r in rows if r['phase']=='WAIT_EXPOSURE']
        assert len(wait)>=85
        assert all(r['air_path_commanded']=='SAMPLE' and r['valve_energized']=='True' and r['pump_pwm_pct']=='80' for r in wait)


def test_emulation_whole_workflow(settings):
    cfg=replace(settings,mode='emulation',baseline_s=1,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=1,recovery_s=1)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));c.app.state.station.open()
        row=done(c,start(c,'COFFEE'));assert row['status']=='COMPLETED',row
        assert c.get('/api/v1/samples/'+row['sample_id']).json()['mode']=='EMULATED'
