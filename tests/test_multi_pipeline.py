import copy
import json
from pathlib import Path
import pytest

from dev_model_fixture import ROOT, trial
from robonose_s3.comparison_models import ComparisonModels, sha
from robonose_s3.handoff_catalog import RECONSTRUCTED_KEYS
from robonose_s3.ensemble import MEMBERS, ENSEMBLES
from robonose_s3.handoff_bme import combine
from robonose_s3.rescnn64 import ResCNN64Predictor
from robonose_s3.inference import InferenceCoordinator


@pytest.fixture(scope='module')
def sample_set(tmp_path_factory):
    root=tmp_path_factory.mktemp('multi')
    ids=[trial(root/'trials'/str(i),i+1,wait=180) for i in range(4)]
    old=ResCNN64Predictor(ROOT/'models/rescnn64/20261119_053351_6b8717',[root])
    registry=ComparisonModels(ROOT/'configs/dev_comparison_models.json',[root],old)
    registry.config['ensemble_trace_root']='runtime/multi_pipeline_20261213/test_traces'
    before={p:sha(p) for p in root.rglob('*') if p.is_file()}
    yield root,ids,registry
    registry.close()
    assert all(sha(p)==digest for p,digest in before.items())


def test_reconstructed_math_promotion_and_gas_only():
    columns={m:{'A':0.,'B':1.,'C':.5} for m in MEMBERS}
    distances={'A':[2.,0,0,0,0,0],'B':[1.,0,0,0,10,0],'C':[3.,0,0,0,10,1]}
    result=combine(columns,[.15,.57,.28],features=distances,cnn_scores={'A':.9,'B':.2,'C':.1})
    assert result['winner_id']=='A' and result['bme_diagnostics']['applied']
    assert result['bme_diagnostics']['without_gas_bme_top']==['B']
    assert next(row for row in result['ranking'] if row['candidate_id']=='A')['base_rank']==3
    assert next(row for row in result['ranking'] if row['candidate_id']=='B')['final_score']>next(row for row in result['ranking'] if row['candidate_id']=='C')['final_score']
    # RH stays: a large RH contribution must not disappear with gas BME.
    distances['B'][5]=100
    result=combine(columns,[.15,.57,.28],features=distances,cnn_scores={'A':.9,'B':.2,'C':.1})
    assert not result['bme_diagnostics']['applied']


def test_bme_ties_missing_reference_and_fixed_normalization():
    columns={m:{'A':0.,'B':0.} for m in MEMBERS}
    result=combine(columns,[.15,.57,.28])
    assert result['status']=='TIED' and result['winner_id'] is None
    assert not result['bme_diagnostics']['applied']
    d={'A':[1,0,0,0,0,0],'B':[0,0,0,0,2,0]}
    result=combine(columns,[.15,.57,.28],features=d,cnn_scores={'A':1.,'B':1.})
    assert not result['bme_diagnostics']['applied']
    fixed=[[0,0,0],[1,1,1]]
    a=combine(columns,[.08,.66,.26],fixed)
    larger={m:{**c,'C':100.} for m,c in columns.items()}
    b=combine(larger,[.08,.66,.26],fixed)
    assert a['ranking'][0]['score']==next(r['score'] for r in b['ranking'] if r['candidate_id']=='A')


def test_registry_reconstruction_approved_and_four_blocked(sample_set):
    _,_,registry=sample_set
    states={m['model_key']:m for m in registry.describe()}
    assert len(states)==13
    for key in RECONSTRUCTED_KEYS:
        assert states[key]['original_runtime_parity'] is False and states[key]['experimental']
        assert states[key]['status']=='AVAILABLE_UNLOADED'
    for key in ('handoff_dms','handoff_moe','handoff_rerank','handoff_multi_rerank'):
        assert states[key]['status']=='UNAVAILABLE'
        with pytest.raises(ValueError):registry.selection(key)


def test_batch_nine_pipelines_top3_and_single_parity(sample_set):
    root,ids,registry=sample_set
    keys=['legacy_rescnn64',*MEMBERS,*ENSEMBLES,*RECONSTRUCTED_KEYS]
    result=registry.compare(ids[0],ids[1:],registry.batch_selection(keys))
    assert result['schema']=='robonose.comparison.multi.v1'
    assert result['used_count']==3 and result['trace_saved']
    assert len(result['rows'])==9
    assert result['cache_stats']['model_loads']=={'legacy_rescnn64':1,'v3':1,'v4':1,'features36':1,'v4_unfiltered':1}
    assert all(n==4 for n in result['cache_stats']['encoded_trials'].values())
    assert json.loads((ROOT/result['trace_path']).read_text())==result
    for row in result['rows']:
        assert len(row['top3'])==3
        single=registry.compare(ids[0],ids[1:],registry.selection(row['model_key']))
        assert [r['candidate_id'] for r in single['ranking']]==[r['candidate_id'] for r in row['top3']]
        assert [r['score'] for r in single['ranking']]==pytest.approx([r['score'] for r in row['top3']])
        if row['model_key'] in RECONSTRUCTED_KEYS:
            assert row['result']['original_runtime_parity'] is False
            assert row['result']['members']['v4']['runtime_smoothing']=='none'
            assert row['result']['members']['v4']['model_key']=='v4_unfiltered'


def test_common_gallery_is_applied_before_ensemble_normalization(monkeypatch,sample_set):
    from robonose_s3 import comparison_worker as worker
    _,ids,registry=sample_set
    original=worker.run
    def simulate(request):
        result=original(request)
        if request['selection']['model_key']=='features36' and len(request['candidate_ids'])==3:
            result['ranking']=[row for row in result['ranking'] if row['candidate_id']!=ids[1]]
            result['skipped_candidates'].append({'candidate_id':ids[1],'reason':'Injected F36-only QC'})
        return result
    monkeypatch.setattr(worker,'run',simulate)
    selection=registry.batch_selection(['v3','features36','ensemble_score'])
    result=worker.run_multi({'bundle':str(registry.bundle),'roots':registry.roots,'manifest':registry.manifest,
        'selection':selection,'reference_id':ids[0],'candidate_ids':ids[1:],
        'v4_smoothing':registry.config['v4_smoothing']})
    assert result['effective_gallery']==sorted(ids[2:])
    assert len(result['skipped_candidates'])==1
    assert all({r['candidate_id'] for r in row['result']['ranking']}==set(ids[2:]) for row in result['rows'])
    assert all(len(row['top3'])==2 for row in result['rows'])


def test_batch_validation_snapshot_and_timeout(sample_set):
    _,ids,registry=sample_set
    for bad in ([],['v3','v3'],'v3',['unknown'],['handoff_dms']):
        with pytest.raises(ValueError):registry.batch_selection(bad)
    jobs=InferenceCoordinator(predictor=registry.legacy,comparison_models=registry)
    with pytest.raises(ValueError,match='not both'):
        jobs.submit_comparison(ids[0],ids[1:],model_key='v3',model_keys=['v3'])
    job=jobs.submit_comparison(ids[0],ids[1:],model_keys=['v3','ensemble_rank'])
    job['payload']['selection']['selections'][0]['model_key']='v4'
    assert jobs.snapshot()[0]['payload']['selection']['selections'][0]['model_key']=='v3'
    jobs.comparison_models=None
    jobs.close()


def test_batch_stale_pipeline_and_self_match(sample_set,monkeypatch):
    _,ids,registry=sample_set
    # Fresh registry isn't necessary for fingerprint checks, which happen before process creation.
    selection=registry.batch_selection(['v3'])
    original=registry._verify
    monkeypatch.setattr(registry,'_verify',lambda key:'changed' if key=='v3' else original(key))
    with pytest.raises(ValueError,match='changed'):registry.compare(ids[0],ids[1:],selection)


def test_batch_timeout_and_reject_self(sample_set):
    _,ids,registry=sample_set
    jobs=InferenceCoordinator(predictor=registry.legacy,comparison_models=registry)
    with pytest.raises(ValueError,match='self'):
        jobs.submit_comparison(ids[0],[ids[0]],model_keys=['v3'])
    timeout=registry.ensemble_timeout
    try:
        registry.ensemble_timeout=.001
        with pytest.raises(TimeoutError,match='terminated'):
            registry.compare(ids[0],ids[1:],registry.batch_selection(['v3','ensemble_score']))
        assert registry.process is None
    finally:registry.ensemble_timeout=timeout


def test_bme_query_fallback_keeps_fusion_without_promotion(sample_set):
    root,ids,registry=sample_set
    identifier=trial(root/'trials/fallback',5,wait=90,route='FILTERED_AIR')
    result=registry.compare(identifier,ids[1:],registry.selection('handoff_fixed_z_bme'))
    assert result['used_count']==3
    assert result['reference_baseline']=='median_last_30_baseline_fallback'
    assert result['bme_diagnostics']['reason']=='NEAR_REFERENCE_UNAVAILABLE'
    assert not result['bme_diagnostics']['applied']


def test_bad_handoff_manifest_does_not_disable_old_batch(tmp_path,sample_set):
    root,ids,_,=sample_set
    config=json.loads((ROOT/'configs/dev_comparison_models.json').read_text())
    manifest=tmp_path/'bad-manifest.json'
    manifest.write_text(json.dumps({'schema':'robonose.handoff.staged.v1','files':[]}))
    config['handoff_manifest']=str(manifest)
    path=tmp_path/'config.json';path.write_text(json.dumps(config))
    registry=ComparisonModels(path,[root])
    registry.config['ensemble_trace_root']='runtime/multi_pipeline_20261213/test_traces'
    try:
        assert all(m['status']=='UNAVAILABLE' for m in registry.describe() if m['model_key'] in RECONSTRUCTED_KEYS)
        result=registry.compare(ids[0],ids[1:],registry.batch_selection(['v3','features36']))
        assert result['used_count']==3 and len(result['rows'])==2
    finally:registry.close()
