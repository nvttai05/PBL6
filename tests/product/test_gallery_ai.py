"""Real weights / generated signals only. Never open Serial or infer accuracy."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from conftest import signup, login
from legacy_fixture import make_sample, seed_sample, MODEL
from test_workflows import until, inference, fast, ready, person, start, done
from product.backend.database import migrate
from product.backend.main import create_app
from product.backend.models import InferenceResult, Measurement, OdorSample
from product.ai_extensions.gallery_z_bme.runtime import GalleryRuntime


def gallery_sample(folder, variation=1, person_id=None):
    # Product envelope and generated full S3 CSV including SAMPLE route.
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from dev_model_fixture import trial
    sample=make_sample(Path(folder).with_name(Path(folder).name+'-envelope'),variation,person_id)
    trial(folder,variation)
    raw=Path(folder)/'raw.csv';meta=json.loads(raw.with_name('metadata.json').read_text())
    sample.update(raw_path=str(raw),raw_sha256=hashlib.sha256(raw.read_bytes()).hexdigest(),metadata=meta)
    return sample


@pytest.fixture(scope='module')
def runtime(tmp_path_factory):
    root=tmp_path_factory.mktemp('gallery-real')
    return GalleryRuntime(MODEL,root),root


def test_real_gallery_uses_common_fronts_scores_person_top3_and_preserves_raw(runtime):
    model,root=runtime
    assert model.statuses['IDENTIFICATION']['status']=='READY',model.statuses
    query=gallery_sample(root/'query',1)
    refs=[gallery_sample(root/f'ref{i}',v,f'person{i}') for i,v in enumerate((1.1,3,8))]
    before={s['raw_path']:Path(s['raw_path']).read_bytes() for s in [query,*refs]}
    out=model.execute('IDENTIFICATION',query,references=refs)
    assert out['decision'] in ('RANKED_ONLY','UNCERTAIN'),out
    assert len(out['candidates'])==3
    assert out['weights']==dict(v3=.15,v4=.57,features36=.28)
    assert out['original_runtime_parity'] is False
    # Independent direct fronts + pure approved fusion, never dev HTTP/registry.
    from robonose_s3.handoff_bme import combine
    import torch
    q,_,_=model._represent(query);columns={m:{} for m in model.gallery_models};dist={};cnn={}
    for ref in refs:
        r,_,_=model._represent(ref)
        for m,front in model.gallery_models.items():columns[m][ref['id']]=front.score(q[m],r[m])
        if q['near_valid'] and r['near_valid']:
            dist[ref['id']]=(q['features36']-r['features36']).square().reshape(6,6).sum(-1).tolist()
            cnn[ref['id']]=float(torch.dot(q['near_cnn'],r['near_cnn']).clamp(-1,1))
    expected=combine(columns,[.15,.57,.28],features=dist,cnn_scores=cnn)
    assert [(r['sample_id'],r['score']) for r in out['candidates']]==[(r['candidate_id'],r['final_score']) for r in expected['ranking']]
    artifact=model.execute('REFERENCE',refs[0],target='person0')['artifact']
    assert {m:len(v) for m,v in artifact['vectors'].items()}=={'v3':64,'v4':192,'features36':36}
    assert artifact['pipeline_fingerprint']==model.pipeline_fingerprint
    for raw,data in before.items():assert Path(raw).read_bytes()==data
    # Multiple legacy references for one person must not produce repeated Top3 names.
    same=[dict(ref,person_id='same') for ref in refs]
    grouped=model.execute('IDENTIFICATION',query,references=same)
    assert len(grouped['candidates'])==1
    assert model.execute('VERIFICATION',query)['reason']=='FUNCTION_REMOVED'


def test_boundary_hash_root_and_coffee_unchanged(runtime,tmp_path):
    model,root=runtime
    outside=gallery_sample(tmp_path/'outside')
    assert model.execute('REFERENCE',outside,target='p')['reason']=='SAMPLE_OUTSIDE_PRODUCT_ROOT'
    q=gallery_sample(root/'coffee')
    from product.ai_extensions.legacy_models.runtime import LegacyRuntime
    legacy=LegacyRuntime(MODEL,1)
    assert model.execute('COFFEE',q)==legacy.execute('COFFEE',q)
    q['raw_sha256']='0'*64
    assert model.execute('REFERENCE',q,target='p')['status']=='UNAVAILABLE'


def test_existing_references_auto_prepare_and_new_query_auto_identifies(settings):
    cfg=replace(settings,ai_adapter='plugin:product.ai_extensions.gallery_z_bme:GalleryZBMEAI',ai_timeout_s=120)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        owner=signup(c)['id'];c.headers.update(login(c))
        refs=[]
        for i in range(3):
            p=c.post('/api/v1/persons',json={'display_name':f'Generated person {i}','consent':True}).json()
            refs.append(gallery_sample(cfg.data_root/f'ref{i}',1+i*2,p['id']))
        q=gallery_sample(cfg.data_root/'query',1.01)
        with c.app.state.sessions() as db:
            for ref in refs:
                seed_sample(db,cfg,owner,ref,True)
                s=db.get(OdorSample,ref['id']);s.qc={'ai_ready':True,'feature_artifact':{'legacy':'retained'}}
                db.commit()
            seed_sample(db,cfg,owner,q)
            s=db.get(OdorSample,q['id']);m=db.get(Measurement,s.measurement_id)
            m.config={**m.config,'user_workflow_version':'simple_user.v1'};db.commit();mid=m.id
        def finished():
            row=c.get('/api/v1/measurements/'+mid).json()
            job=row.get('workflow_job')
            return row if job and job['status'] not in ('PENDING','RUNNING') else None
        result=until(finished,60)
        assert result['workflow_job']['status']=='SUCCEEDED',result
        assert len(result['workflow_job']['payload']['candidates'])==3
        assert all(r['display_name'].startswith('Generated person') for r in result['workflow_job']['payload']['candidates'])
        with c.app.state.sessions() as db:
            for ref in refs:
                qc=db.get(OdorSample,ref['id']).qc
                assert qc['feature_artifact']=={'legacy':'retained'}
                assert qc['pipeline_artifacts']
            assert db.scalar(select(func.count()).select_from(InferenceResult).where(InferenceResult.sample_id==q['id']))==1
        assert c.app.state.station.state=='OFFLINE'
        assert c.post('/api/v1/measurements',json={'purpose':'VERIFICATION','idempotency_key':str(uuid.uuid4())}).status_code==422
        assert c.post('/api/v1/samples/'+q['id']+'/inferences',json={'task':'VERIFICATION','idempotency_key':str(uuid.uuid4())}).status_code==422


def test_enrollment_auto_replace_cancel_and_no_duplicate_jobs(ready):
    p=person(ready)
    first=done(ready,start(ready,'ENROLLMENT',p['id']))
    until(lambda:ready.get('/api/v1/measurements/'+first['id']).json().get('workflow_job'))
    second=done(ready,start(ready,'ENROLLMENT',p['id']))
    assert second['reference_status']=='REGISTERED'
    assert second['person_name']==p['display_name']
    assert ready.get('/api/v1/samples/'+first['sample_id']).json()['reference_status']=='REVOKED'
    third=start(ready,'ENROLLMENT',p['id'])
    ready.post('/api/v1/measurements/'+third['id']+'/cancel',json={})
    assert done(ready,third)['status']=='CANCELLED'
    assert ready.get('/api/v1/samples/'+second['sample_id']).json()['reference_status']=='REGISTERED'
    q=done(ready,start(ready))
    job=until(lambda:(j if (j:=ready.get('/api/v1/measurements/'+q['id']).json().get('workflow_job')) and j['status']=='SUCCEEDED' else None))
    time.sleep(1)
    assert len(ready.get('/api/v1/samples/'+q['sample_id']+'/inferences').json())==1
    assert job['synthetic'] is True


def test_durable_auto_job_recovered_with_same_id_without_opening_device(ready):
    from product.backend.services.ai import AIService
    q=done(ready,start(ready,'COFFEE'))
    job=until(lambda:(j if (j:=ready.get('/api/v1/measurements/'+q['id']).json().get('workflow_job')) and j['status']=='SUCCEEDED' else None))
    ready.app.state.ai.close()
    ready.app.state.station.end()
    with ready.app.state.sessions() as db:
        row=db.get(InferenceResult,job['id']);row.status='RUNNING';row.payload={};db.commit()
    ready.app.state.ai=AIService(ready.app.state.settings,ready.app.state.sessions)
    restored=until(lambda:(r if (r:=ready.get('/api/v1/inferences/'+job['id']).json())['status']=='SUCCEEDED' else None))
    assert restored['id']==job['id']
    assert len(ready.get('/api/v1/samples/'+q['sample_id']+'/inferences').json())==1
    assert ready.app.state.station.state=='OFFLINE'


@pytest.mark.skipif(__import__('os').environ.get('ROBONOSE_GALLERY_FULL_PROTOCOL_TEST')!='1',reason='330s real-time emulator Gallery check; explicit opt in')
def test_full_emulated_capture_auto_gallery_reference_and_query(settings):
    cfg=replace(settings,mode='emulation',ai_adapter='plugin:product.ai_extensions.gallery_z_bme:GalleryZBMEAI',ai_timeout_s=120)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        owner=signup(c)['id'];c.headers.update(login(c));p=person(c)
        c.app.state.station.open()
        m=start(c,'ENROLLMENT',p['id'])
        def finished():
            row=c.get('/api/v1/measurements/'+m['id']).json()
            return row if row['status'] not in ('CREATED','CAPTURING','FINALIZING','PENDING_SYNC') else None
        row=until(finished,375)
        assert row['status']=='COMPLETED' and row['reference_status']=='REGISTERED',row
        job=until(lambda:(j if (j:=c.get('/api/v1/measurements/'+m['id']).json().get('workflow_job')) and j['status'] not in ('PENDING','RUNNING') else None),60)
        assert job['status']=='SUCCEEDED',job
        assert job['payload']['artifact']['schema']=='robonose.product.gallery_z_bme.reference.v1'
        query=gallery_sample(cfg.data_root/'synthetic-query',1)
        query['mode']='EMULATED'
        with c.app.state.sessions() as db:seed_sample(db,cfg,owner,query)
        out=inference(c,query['id'],'IDENTIFICATION')
        assert out['status']=='SUCCEEDED' and out['payload']['candidates'][0]['person_id']==p['id'],out
        assert c.app.state.station.state=='READY'
