import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from dev_model_fixture import ROOT,trial
from robonose_s3.comparison_models import ComparisonModels,sha
from robonose_s3.rescnn64 import ResCNN64Predictor


@pytest.fixture
def samples(tmp_path):
    root=tmp_path/'samples'
    ids=[trial(root/'trials'/name,i+1,wait=180) for i,name in enumerate(('Duong_query','Tai_ref','Phuc_ref'))]
    return root,ids


@pytest.fixture
def registry(samples):
    root,ids=samples
    old=ResCNN64Predictor(ROOT/'models/rescnn64/20261119_053351_6b8717',[root])
    reg=ComparisonModels(ROOT/'configs/dev_comparison_models.json',[root],old)
    yield reg
    reg.close()


@pytest.mark.parametrize('key',['legacy_rescnn64','v3','v4','features36'])
def test_all_four_models_real_weights_raw_immutable_and_baseline(registry,samples,key):
    root,ids=samples
    before={p:sha(p) for p in root.rglob('*') if p.is_file()}
    result=registry.compare(ids[0],ids[1:],registry.selection(key))
    assert len(result['ranking'])==2 and result['synthetic_prediction'] is False
    assert result['model_key']==key and result['calibrated'] is False
    assert result['embedding_dims']=={'legacy_rescnn64':64,'v3':64,'v4':192,'features36':36}[key]
    scores=[r['score'] for r in result['ranking']]
    assert scores==sorted(scores,reverse=True)
    assert all(sha(p)==h for p,h in before.items())
    if key=='features36':
        assert result['reference_baseline']=='median_30_seconds_before_exposure'
        assert all(r['distance']==-r['score'] for r in result['ranking'])
    elif key=='v4':
        assert result['runtime_smoothing']=='light3_ma3_replicate_filtered.v1'
        assert result['smoothing_provenance']=='user_approved_replacement_not_training_parity'
    else:assert all(-1<=score<=1 for score in scores)


@pytest.mark.parametrize('key',['v3','features36'])
def test_parity_against_unmodified_handoff_cli(registry,samples,key):
    root,ids=samples
    result=registry.compare(ids[0],ids[1:],registry.selection(key))
    proc=subprocess.run([sys.executable,'-B',str(ROOT/'BAN_GIAO_ROBONOSE_3_MODELS/predict.py'),
        '--model',key,'--query',str(root/'trials/Duong_query'),'--candidate',str(root/'trials/Tai_ref'),str(root/'trials/Phuc_ref')],
        capture_output=True,text=True,timeout=60)
    assert proc.returncode==0,proc.stderr
    expected=json.loads(proc.stdout)
    assert [x['candidate_id'] for x in result['ranking']]==[x['trial_id'] for x in expected['ranking']]
    np.testing.assert_allclose([x['score'] for x in result['ranking']],[x['score'] for x in expected['ranking']],rtol=1e-6,atol=1e-7)


def test_features_fallback_and_partial_invalid_candidate(registry,samples):
    root,ids=samples
    fallback=trial(root/'trials/fallback',4,wait=90,route='FILTERED_AIR')
    bad=trial(root/'trials/incomplete',5)
    path=root/'trials/incomplete/metadata.json';m=json.loads(path.read_text());m['export_finalized']=False;path.write_text(json.dumps(m))
    result=registry.compare(ids[0],[fallback,bad],registry.selection('features36'))
    assert result['ranking'][0]['baseline_reference']=='median_last_30_baseline_fallback'
    assert result['skipped_candidates'][0]['candidate_id']==bad


def test_changed_assets_and_unknown_model_fail(registry,samples,monkeypatch):
    with pytest.raises(ValueError,match='Unknown'):registry.selection('other')
    selection=registry.selection('v3')
    monkeypatch.setattr(registry,'_verify',lambda key:'changed')
    with pytest.raises(ValueError,match='no longer'):registry.compare(samples[1][0],samples[1][1:],selection)


def test_v4_replicate_three_point_only_filtered_branch():
    import torch
    from robonose_s3.comparison_worker import encode_v4_approved
    class CNN:
        def encode(self,value):return value.flatten(1)
    class Model:
        cnn=CNN();fusion=[.6,.2,.2]
        correctors=[lambda context,value:value,lambda context,value:value]
    data=np.array([[[1,2,9],[2,4,8],[3,6,9],[0,0,0],[1,1,1],[2,2,2]]],dtype=np.float32)
    actual=encode_v4_approved(Model(),{'model_input':data[0],'baseline_context':np.zeros(36,dtype=np.float32)})
    filtered=(np.concatenate((data[:,:,:1],data,data[:,:,-1:]),axis=2))
    filtered=(filtered[:,:,:-2]+filtered[:,:,1:-1]+filtered[:,:,2:])/3
    expected=np.concatenate((data.flatten()*.6**.5,data.flatten()*.2**.5,filtered.flatten()*.2**.5))
    np.testing.assert_allclose(actual.numpy(),expected,rtol=1e-6)


def test_per_job_snapshot_and_no_global_predictor_switch(registry,samples):
    from robonose_s3.inference import InferenceCoordinator
    from conftest import wait_until
    ids=samples[1];old=registry.legacy
    jobs=InferenceCoordinator(predictor=old,comparison_models=registry)
    first=jobs.submit_comparison(ids[0],ids[1:],'v3')
    second=jobs.submit_comparison(ids[0],ids[1:],'features36')
    first['payload']['selection']['model_key']='v4'  # Returned object cannot mutate queued work.
    try:
        jobs.start()
        wait_until(lambda: all(j['state'] in ('SUCCEEDED','FAILED') for j in jobs.snapshot()),timeout=60)
        results=jobs.snapshot()
        assert all(j['state']=='SUCCEEDED' for j in results),results
        assert [j['result']['model_key'] for j in results]==['v3','features36']
        assert jobs.predictor is old
    finally:jobs.close()


def test_reject_self_duplicates_and_timeout_reaps_worker(registry,samples):
    from robonose_s3.inference import InferenceCoordinator
    ids=samples[1];jobs=InferenceCoordinator(predictor=registry.legacy,comparison_models=registry)
    with pytest.raises(ValueError,match='self'):jobs.submit_comparison(ids[0],[ids[0]],'v3')
    with pytest.raises(ValueError,match='unique'):jobs.submit_comparison(ids[0],[ids[1],ids[1]],'v3')
    registry.timeout=.001
    with pytest.raises(TimeoutError,match='terminated'):registry.compare(ids[0],ids[1:],registry.selection('v3'))
    assert registry.process is None


def test_one_corrupt_head_does_not_disable_other_models(tmp_path,samples):
    import shutil
    bundle=tmp_path/'bundle';shutil.copytree(ROOT/'BAN_GIAO_ROBONOSE_3_MODELS',bundle)
    (bundle/'01_V3/identity_corrector.pt').write_bytes(b'corrupt test copy')
    config=json.loads((ROOT/'configs/dev_comparison_models.json').read_text())
    config['bundle_root']=str(bundle)
    path=tmp_path/'config.json';path.write_text(json.dumps(config))
    reg=ComparisonModels(path,[samples[0]])
    try:
        states={m['model_key']:m['status'] for m in reg.describe()}
        assert states['v3']=='UNAVAILABLE'
        assert states['v4']==states['features36']=='AVAILABLE_UNLOADED'
    finally:reg.close()
