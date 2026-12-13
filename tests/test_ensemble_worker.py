import copy
import json
from pathlib import Path
import pytest

from dev_model_fixture import ROOT, trial
from robonose_s3.comparison_models import ComparisonModels, sha
from robonose_s3.ensemble import MEMBERS, ENSEMBLES, fuse


@pytest.fixture(scope='module')
def ensemble_data(tmp_path_factory):
    root=tmp_path_factory.mktemp('ensemble')
    ids=[trial(root/'trials'/str(i),i+1,wait=180) for i in range(4)]
    reg=ComparisonModels(ROOT/'configs/dev_comparison_models.json',[root])
    reg.config['ensemble_trace_root']='runtime/ensemble_20261209/test_traces'
    before={str(p):sha(p) for p in root.rglob('*') if p.is_file()}
    yield root,ids,reg,before
    reg.close()
    assert all(sha(p)==h for p,h in before.items())


def test_registry_seven_keys_and_snapshot(ensemble_data):
    root,ids,reg,_=ensemble_data
    assert len(reg.describe())==13
    selected=reg.selection('ensemble_rank')
    assert selected['profile']['weights']=={m:1/3 for m in MEMBERS}
    selected['profile']['k']=1
    assert reg.selection('ensemble_rank')['profile']['k']==60


@pytest.mark.parametrize('key',ENSEMBLES)
def test_real_weights_common_gallery_trace_and_member_parity(ensemble_data,key):
    root,ids,reg,_=ensemble_data
    result=reg.compare(ids[0],ids[1:],reg.selection(key))
    assert result['used_count']==3 and result['synthetic_prediction'] is False
    assert result['reference_mode']=='SIMULATED'
    assert result['trace_saved'],result.get('trace_error')
    assert json.loads((ROOT/result['trace_path']).read_text())==result
    for m in MEMBERS:
        single=reg.compare(ids[0],ids[1:],reg.selection(m))
        assert single['ranking']==result['members'][m]['ranking']
    scores={m:{r['candidate_id']:r['score'] for r in result['members'][m]['ranking']} for m in MEMBERS}
    expected=fuse(scores,result['profile'])
    assert result['winner_id']==expected['winner_id'] and result['status']==expected['status']
    assert [r['score'] for r in result['ranking']]==[r['score'] for r in expected['ranking']]


def test_member_candidate_failure_uses_intersection(monkeypatch,ensemble_data):
    from robonose_s3 import comparison_worker as worker
    _,ids,reg,_=ensemble_data
    original=worker.run
    def fake(request):
        key=request['selection']['model_key']
        result=original(request)
        if key=='features36':
            result['ranking']=[r for r in result['ranking'] if r['candidate_id']!=ids[1]]
            result['skipped_candidates'].append({'candidate_id':ids[1],'reason':'Injected F36-only QC failure'})
        return result
    monkeypatch.setattr(worker,'run',fake)
    selected=reg.selection('ensemble_rank')
    result=worker.run_ensemble({'bundle':str(reg.bundle),'roots':reg.roots,'manifest':reg.manifest,
        'v4_smoothing':reg.config['v4_smoothing'],'selection':selected,'reference_id':ids[0],'candidate_ids':ids[1:]})
    assert result['effective_gallery']==sorted(ids[2:])
    assert result['skipped_candidates'][0]['models']==['features36']
    assert all(set(r['component_ranks'])==set(MEMBERS) for r in result['ranking'])


def test_query_invalid_duplicate_and_timeout(ensemble_data):
    root,ids,reg,_=ensemble_data
    with pytest.raises(ValueError,match='Duplicate'):
        reg.compare(ids[0],[ids[0]],reg.selection('ensemble_vote'))
    old=reg.ensemble_timeout;reg.ensemble_timeout=.001
    try:
        with pytest.raises(TimeoutError,match='terminated'):
            reg.compare(ids[0],ids[1:],reg.selection('ensemble_vote'))
        assert reg.process is None
    finally:reg.ensemble_timeout=old


def test_trace_failure_does_not_fake_persistence(ensemble_data):
    *_,reg,before=ensemble_data
    old=reg.config['ensemble_trace_root'];reg.config['ensemble_trace_root']='data/forbidden'
    result={'status':'RANKED'}
    try:
        reg._save_trace(result)
        assert not result['trace_saved'] and 'inside workspace runtime' in result['trace_error']
    finally:reg.config['ensemble_trace_root']=old


def test_missing_profile_isolated_from_single_models_and_hash_change(tmp_path,ensemble_data):
    root,_,_,_=ensemble_data
    config=json.loads((ROOT/'configs/dev_comparison_models.json').read_text())
    config['ensemble_profiles']=str(tmp_path/'profiles.json')
    cfg=tmp_path/'config.json';cfg.write_text(json.dumps(config))
    registry=ComparisonModels(cfg,[root])
    try:
        assert registry.selection('v3')['status']=='AVAILABLE_UNLOADED'
        assert all(m['status']=='UNAVAILABLE' for m in registry.describe() if m['model_key'] in ENSEMBLES)
    finally:registry.close()
    profiles=tmp_path/'profiles.json'
    profiles.write_bytes((ROOT/'configs/dev_ensemble_profiles.json').read_bytes())
    registry=ComparisonModels(cfg,[root])
    try:
        selected=registry.selection('ensemble_vote')
        document=json.loads(profiles.read_text());document['profiles']['ensemble_vote']['version']='changed'
        profiles.write_text(json.dumps(document))
        with pytest.raises(ValueError,match='profiles changed'): registry.selection('ensemble_vote')
        with pytest.raises(ValueError,match='profiles changed'): registry.compare('q',[],selected)
    finally:registry.close()


def test_invalid_candidate_common_skip_and_invalid_query_fails(tmp_path,ensemble_data):
    root,ids,reg,_=ensemble_data
    bad=trial(root/'trials'/'incomplete',5)
    path=root/'trials/incomplete/metadata.json'
    meta=json.loads(path.read_text());meta['export_finalized']=False;path.write_text(json.dumps(meta))
    result=reg.compare(ids[0],[ids[1],bad],reg.selection('ensemble_rank'))
    assert result['effective_gallery']==[ids[1]]
    assert result['skipped_candidates'][0]['candidate_id']==bad
    assert set(result['skipped_candidates'][0]['models'])==set(MEMBERS)
    with pytest.raises(ValueError,match='finalized'):
        reg.compare(bad,[ids[1]],reg.selection('ensemble_rank'))


def test_internal_member_failure_is_not_qc_skip(monkeypatch,ensemble_data):
    from robonose_s3 import comparison_worker as worker
    _,ids,reg,_=ensemble_data
    original=worker.run
    def fail(request):
        if request['selection']['model_key']=='v4': raise RuntimeError('Injected internal failure')
        return original(request)
    monkeypatch.setattr(worker,'run',fail)
    with pytest.raises(RuntimeError,match='internal'):
        worker.run_ensemble({'bundle':str(reg.bundle),'roots':reg.roots,'manifest':reg.manifest,
            'v4_smoothing':reg.config['v4_smoothing'],'selection':reg.selection('ensemble_vote'),
            'reference_id':ids[0],'candidate_ids':ids[1:]})


def test_trace_retention_only_own_files(tmp_path,ensemble_data):
    *_,reg,before=ensemble_data
    old=dict(reg.config)
    root=ROOT/'runtime/ensemble_20261209/retention-test'
    root.mkdir(parents=True,exist_ok=True)
    sentinel=root/'unrelated.json';sentinel.write_text('keep')
    try:
        reg.config.update(ensemble_trace_root=str(root.relative_to(ROOT)),ensemble_trace_max_files=2)
        for i in range(3):
            result={'test':i};reg._save_trace(result);assert result['trace_saved']
        assert len(list(root.glob('ensemble-*.json')))==2
        assert sentinel.read_text()=='keep'
    finally:reg.config=old


def test_offline_benchmark_smoke_keeps_failures_in_denominator(tmp_path,ensemble_data):
    from scripts.benchmark_dev_ensemble import evaluate
    _,ids,reg,_=ensemble_data
    manifest={'schema':'robonose.ensemble.benchmark.v1',
        'split_description':'Synthetic software fixture only; no accuracy claim',
        'labels':dict(zip(ids,['A','A','B','C'])),
        'queries':[{'reference_id':ids[0],'candidate_ids':ids[1:]},
                   {'reference_id':ids[0],'candidate_ids':[ids[0]]}]}
    result=evaluate(manifest,reg,tmp_path)
    assert result['query_count']==2 and result['failures']==1
    assert all(result['summary'][m]['coverage']<=.5 for m in (*MEMBERS,*ENSEMBLES))
    assert (tmp_path/'benchmark.json').is_file()
