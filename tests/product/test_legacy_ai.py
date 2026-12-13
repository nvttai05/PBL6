import csv
from dataclasses import replace
import hashlib
import json
import os
import time

import pytest
np = pytest.importorskip('numpy', reason='Optional AI dependencies: install requirements-ai.txt')
pytest.importorskip('torch', reason='Optional AI dependencies: install requirements-ai.txt')
from fastapi.testclient import TestClient

from conftest import signup, login
from legacy_fixture import MODEL, make_sample, seed_sample
from test_workflows import person, inference
from product.ai_extensions.legacy_models import LegacyModelsAI
from product.ai_extensions.legacy_models.runtime import LegacyRuntime
from product.backend.database import migrate
from product.backend.main import create_app
from product.backend.models import Measurement, OdorSample


@pytest.fixture(scope='module')
def runtime():
    return LegacyRuntime(MODEL)


def test_tensor_embedding_and_coffee_parity_with_unchanged_legacy(runtime, tmp_path):
    from robonose_s3.rescnn64 import ResCNN64Predictor
    from robonose_s3.coffee_detection import predict_trial
    sample = make_sample(tmp_path/'sample')
    original = ResCNN64Predictor(MODEL, [tmp_path])
    old, info = original._embedding(sample['metadata']['trial_id'])
    new, _ = runtime._encode(sample)
    np.testing.assert_allclose(new, old.numpy()[0], rtol=1e-6, atol=1e-7)
    with open(sample['raw_path'], encoding='utf-8', newline='') as handle:
        coffee = predict_trial(list(csv.DictReader(handle)))
    assert coffee['status']=='PREDICTED'
    assert runtime.execute('COFFEE',sample)['decision']==('DETECTED' if coffee['has_coffee'] else 'NOT_DETECTED')
    assert hashlib.sha256(open(sample['raw_path'],'rb').read()).hexdigest()==sample['raw_sha256']


def test_real_gallery_is_dynamic_uncalibrated_and_excludes_self(runtime,tmp_path):
    q=make_sample(tmp_path/'q')
    refs=[make_sample(tmp_path/'a',2,'new-person'),make_sample(tmp_path/'b',3,'new-person'),
          make_sample(tmp_path/'c',4,'other-person')]
    r=runtime.execute('IDENTIFICATION',q,references=[q,*refs])
    assert r['decision']=='RANKED_ONLY' and r['calibrated'] is False
    assert {x['person_id'] for x in r['candidates']}=={'new-person','other-person'}
    assert len(r['candidates'])==2 and 'predicted_id' not in r
    v=runtime.execute('VERIFICATION',q,'new-person',refs)
    assert v['decision']=='SIMILARITY_ONLY' and len(v['candidates'])==1
    assert runtime.execute('IDENTIFICATION',q,references=[q])['status']=='NO_REFERENCE'
    artifact=runtime.execute('REFERENCE',refs[0],'new-person')['artifact']
    assert len(artifact['embedding'])==64 and artifact['raw_sha256']==refs[0]['raw_sha256']


@pytest.mark.parametrize('damage',['duration','profile','invalid','hash','protocol','finalized'])
def test_invalid_sample_is_unavailable_without_altering_raw(runtime,tmp_path,damage):
    sample=make_sample(tmp_path/'s')
    if damage=='duration':sample['config']['baseline_s']=2
    elif damage=='protocol':sample['collection_protocol_version']='other'
    elif damage=='hash':sample['raw_sha256']='0'*64
    else:
        path=tmp_path/'s'/'metadata.json'
        meta=json.loads(path.read_text())
        if damage=='profile':meta['config']['device_configuration']['profile_id']='pi-profile'
        elif damage=='finalized':meta['export_finalized']=False
        elif damage=='invalid':
            p=tmp_path/'s'/'raw.csv';p.write_bytes(p.read_bytes().replace(b'10000.0',b'NaN'))
            sample['raw_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
        path.write_text(json.dumps(meta))
    before=hashlib.sha256(open(sample['raw_path'],'rb').read()).hexdigest()
    assert runtime.execute('REFERENCE',sample,'person')['status']=='UNAVAILABLE'
    assert hashlib.sha256(open(sample['raw_path'],'rb').read()).hexdigest()==before


def test_missing_identity_does_not_disable_coffee(tmp_path):
    runtime=LegacyRuntime(tmp_path/'absent')
    assert runtime.statuses['REFERENCE']['status']=='MODEL_NOT_CONFIGURED'
    assert runtime.statuses['COFFEE']['status']=='READY'
    assert runtime.execute('COFFEE',make_sample(tmp_path/'q'))['decision'] in ('DETECTED','NOT_DETECTED')


def test_worker_is_separate_cached_status_and_closes(settings):
    adapter=LegacyModelsAI(settings)
    try:
        assert adapter.get_model_status('REFERENCE')['status']=='READY'
        assert adapter.process.pid and adapter.process.pid!=__import__('os').getpid()
        for _ in range(20):assert adapter.get_model_status('COFFEE')['status']=='READY'
    finally:adapter.close()
    assert not adapter.process.is_alive()


def test_worker_timeout_kills_child(settings,tmp_path):
    adapter=LegacyModelsAI(settings)
    try:
        adapter.timeout=0
        result=adapter.detect_coffee(make_sample(tmp_path/'q'))
        assert result['status']=='FAILED' and not adapter.process.is_alive()
        assert adapter.get_model_status('COFFEE')['status']=='MODEL_NOT_CONFIGURED'
    finally:adapter.close()


def test_real_models_through_product_api_and_consent(settings):
    cfg=replace(settings,ai_adapter='plugin:product.ai_extensions.legacy_models:LegacyModelsAI')
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        owner=signup(c)['id'];c.headers.update(login(c));p=person(c)
        ref=make_sample(cfg.data_root/'fixtures'/'ref',2,p['id'])
        query=make_sample(cfg.data_root/'fixtures'/'query')
        with c.app.state.sessions() as db:
            seed_sample(db,cfg,owner,ref,True);seed_sample(db,cfg,owner,query)
        status=c.get('/api/v1/models/status').json()
        assert all(v['status']=='READY' and not v['synthetic'] for v in status.values())
        result=inference(c,ref['id'],'REFERENCE',p['id'])
        assert result['status']=='SUCCEEDED',result
        with c.app.state.sessions() as db:assert db.get(OdorSample,ref['id']).qc['ai_ready']
        for task,decision in [('IDENTIFICATION','RANKED_ONLY'),('VERIFICATION','SIMILARITY_ONLY')]:
            result=inference(c,query['id'],task,p['id'] if task=='VERIFICATION' else None)
            assert result['status']=='SUCCEEDED' and result['payload']['decision']==decision,result
            assert result['payload']['candidates'][0]['person_id']==p['id']
            assert not result['synthetic'] and not result['payload']['calibrated']
        assert inference(c,query['id'],'COFFEE')['status']=='SUCCEEDED'
        assert c.patch('/api/v1/persons/'+p['id'],json={'display_name':'An','consent':False}).status_code==200
        assert inference(c,query['id'],'IDENTIFICATION')['status']=='NO_REFERENCE'
        with c.app.state.sessions() as db:
            s=db.get(OdorSample,query['id']);m=db.get(Measurement,s.measurement_id)
            m.config={**m.config,'exposure_s':2};db.commit()
        result=inference(c,query['id'],'COFFEE')
        assert result['status']=='UNAVAILABLE' and 'DURATIONS' in result['payload']['reason']
        assert c.app.state.station.state=='OFFLINE'


def test_selected_query_is_used_by_real_model_as_new_reference(settings):
    cfg=replace(settings,ai_adapter='plugin:product.ai_extensions.legacy_models:LegacyModelsAI')
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        owner=signup(c)['id'];c.headers.update(login(c));p=person(c)
        old=make_sample(cfg.data_root/'fixtures/old',2,p['id'])
        chosen=make_sample(cfg.data_root/'fixtures/first-query',3)
        query=make_sample(cfg.data_root/'fixtures/second-query',4)
        with c.app.state.sessions() as db:
            seed_sample(db,cfg,owner,old,True);seed_sample(db,cfg,owner,chosen);seed_sample(db,cfg,owner,query)
        changed=c.post('/api/v1/persons/'+p['id']+'/reference',json={'sample_id':chosen['id']})
        assert changed.status_code==200,changed.text
        assert changed.json()['replaced_sample_ids']==[old['id']]
        assert inference(c,chosen['id'],'REFERENCE',p['id'])['status']=='SUCCEEDED'
        result=inference(c,query['id'],'VERIFICATION',p['id'])
        assert result['status']=='SUCCEEDED' and result['payload']['decision']=='SIMILARITY_ONLY',result
        assert result['payload']['candidates'][0]['sample_id']==chosen['id']
        assert [r['sample_id'] for r in result['payload']['reference_snapshot']]==[chosen['id']]
        assert not result['synthetic']
        assert hashlib.sha256(open(chosen['raw_path'],'rb').read()).hexdigest()==chosen['raw_sha256']


def test_real_worker_during_emulated_capture(settings):
    from test_workflows import start, done
    cfg=replace(settings,mode='emulation',baseline_s=2,wait_prepare_s=1,wait_stabilize_s=1,
                exposure_s=2,recovery_s=2,ai_adapter='plugin:product.ai_extensions.legacy_models:LegacyModelsAI')
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        owner=signup(c)['id'];c.headers.update(login(c));p=person(c)
        query=make_sample(cfg.data_root/'fixtures/query');ref=make_sample(cfg.data_root/'fixtures/ref',2,p['id'])
        query['mode']=ref['mode']='EMULATED'
        with c.app.state.sessions() as db:
            seed_sample(db,cfg,owner,ref,True);seed_sample(db,cfg,owner,query)
        c.app.state.station.open()
        m=start(c,'COFFEE')
        for task in ('IDENTIFICATION','VERIFICATION','COFFEE'):
            result=inference(c,query['id'],task,p['id'] if task=='VERIFICATION' else None)
            assert result['status']=='SUCCEEDED',result
        row=done(c,m)
        assert row['status']=='COMPLETED',row
        assert c.app.state.station.snapshot()['station_status']=='READY'


def test_tampered_identity_manifest_rejected_coffee_still_ready(tmp_path):
    import shutil
    model=tmp_path/'model';shutil.copytree(MODEL,model)
    (model/'model.json').write_text('{}')
    runtime=LegacyRuntime(model)
    assert runtime.statuses['IDENTIFICATION']['status']=='MODEL_NOT_CONFIGURED'
    assert runtime.statuses['COFFEE']['status']=='READY'


@pytest.mark.skipif(os.environ.get('ROBONOSE_AI_FULL_PROTOCOL_TEST')!='1', reason='330s real-time emulator check; opt in explicitly')
def test_full_emulated_collection_then_real_reference(settings):
    from test_workflows import start, until
    cfg=replace(settings,mode='emulation',ai_adapter='plugin:product.ai_extensions.legacy_models:LegacyModelsAI')
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));p=person(c)
        c.app.state.station.open()
        m=start(c,'ENROLLMENT',p['id'])
        def completed():
            r=c.get('/api/v1/measurements/'+m['id']).json()
            return r if r['status'] not in ('CREATED','CAPTURING','FINALIZING','PENDING_SYNC') else None
        row=until(completed,timeout=375)
        assert row['status']=='COMPLETED',row
        result=inference(c,row['sample_id'],'REFERENCE',p['id'])
        assert result['status']=='SUCCEEDED',result
        result=inference(c,row['sample_id'],'COFFEE')
        assert result['status']=='SUCCEEDED',result
