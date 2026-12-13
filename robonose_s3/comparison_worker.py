"""Read-only, per-job model execution isolated from the serial owner."""
from datetime import datetime, timezone
import csv
import hashlib
import json
from pathlib import Path
import sys


def encode_v4_approved(model, arrays):
    """User-approved replacement for undocumented light3: filtered branch only."""
    import torch
    from torch.nn import functional as F
    with torch.inference_mode():
        tensor=torch.from_numpy(arrays['model_input'][None])
        context=torch.from_numpy(arrays['baseline_context'][None])
        filtered=F.avg_pool1d(F.pad(tensor,(1,1),mode='replicate'),kernel_size=3,stride=1)
        vectors=[model.cnn.encode(tensor),model.cnn.encode(model.correctors[0](context,tensor)),
                 model.cnn.encode(model.correctors[1](context,filtered))]
        return torch.cat([v*w**.5 for v,w in zip(vectors,model.fusion,strict=True)],dim=-1)[0]


def run(request):
    bundle=Path(request['bundle']).resolve()
    selection=request['selection'];key=selection['model_key']
    from .ensemble import ENSEMBLES
    if key in ENSEMBLES:return run_ensemble(request)
    if key=='legacy_rescnn64':return run_legacy(request)
    from .comparison_models import FOLDERS, sha
    # Verify source BEFORE importing the externally supplied Python modules.
    names=['predict.py','preprocess.py','handoff_core/__init__.py','handoff_core/core.py',
           'handoff_core/signals.py','shared_rescnn64/model.json','shared_rescnn64/bundle_artifact.json',
           FOLDERS[key]+'/parameters.json']
    if key!='features36':names+=['shared_rescnn64/model.pt',FOLDERS[key]+('/identity_corrector.pt' if key=='v3' else '/identity_ensemble.pt')]
    for name in names:
        if sha(bundle/name)!=request['manifest']['files'][name]:raise ValueError('Artifact checksum mismatch: '+name)
    sys.path.insert(0,str(bundle))
    import torch
    import predict
    import preprocess
    import handoff_core.core as bundled_core
    for module,name in ((predict,'predict.py'),(preprocess,'preprocess.py'),(bundled_core,'handoff_core/core.py')):
        if Path(module.__file__).resolve()!=(bundle/name).resolve():raise ValueError('Bundled module import collision')
    from predict import TrialModel
    from robonose_s3.rescnn64 import TrialResolver
    torch.set_num_threads(1)
    model=TrialModel(key)
    if key=='v4':
        if request.get('v4_smoothing')!='light3_ma3_replicate_filtered.v1':raise ValueError('Unsupported V4 smoothing')
        state=torch.load(bundle/'02_V4/identity_ensemble.pt',map_location='cpu',weights_only=True)
        if state.get('smoothing')!='light3':raise ValueError('Unexpected checkpoint smoothing')
    resolver=TrialResolver(request['roots'])
    before={}
    def encode(identifier):
        folder=resolver.resolve(identifier)
        raw=(folder/'raw.csv').resolve(strict=True);metadata=(folder/'metadata.json').resolve(strict=True)
        if not any(raw.is_relative_to(Path(root)) and metadata.is_relative_to(Path(root)) for root in request['roots']):
            raise ValueError('Sample files outside permitted roots')
        meta=json.loads(metadata.read_text(encoding='utf-8-sig'))
        if meta.get('status')!='COMPLETE' or not meta.get('export_finalized'):
            raise ValueError('Sample must be COMPLETE and finalized')
        hashes=(sha(raw),sha(metadata));before[str(folder)]=hashes
        arrays,info=model.preprocessor.prepare(folder)
        vector=encode_v4_approved(model,arrays) if key=='v4' else model.encode_prepared(arrays)
        dimension={'v3':64,'v4':192,'features36':36}[key]
        if tuple(vector.shape)!=(dimension,) or not torch.isfinite(vector).all():raise RuntimeError('Invalid model vector')
        if key!='features36' and not torch.isclose(vector.norm(),torch.tensor(1.),atol=1e-4):raise RuntimeError('Invalid embedding norm')
        if hashes!=(sha(raw),sha(metadata)):raise RuntimeError('Sample changed during preprocessing')
        if hashes[0]!=info['raw_sha256']:raise RuntimeError('Input hash changed during preprocessing')
        return vector,info
    query,query_info=encode(request['reference_id'])
    seen_ids={query_info['trial_id']};seen_hashes={query_info['raw_sha256']}
    ranking=[];skipped=[]
    for order,identifier in enumerate(request['candidate_ids'],1):
        try:vector,info=encode(identifier)
        except (OSError,ValueError,KeyError,csv.Error) as e:
            skipped.append({'candidate_id':identifier,'reason':str(e)});continue
        if info['trial_id'] in seen_ids or info['raw_sha256'] in seen_hashes:
            raise ValueError('Duplicate trial UUID or raw hash in comparison')
        seen_ids.add(info['trial_id']);seen_hashes.add(info['raw_sha256'])
        score=model.score(query,vector)
        if not torch.isfinite(torch.tensor(score)):raise ValueError('Nonfinite comparison score')
        row={'candidate_id':identifier,'input_order':order,'score':score,
             'raw_sha256':info['raw_sha256'],'baseline_reference':info['baseline_reference'],'warnings':info['warnings']}
        if key=='features36':row['distance']=-score
        else:row['similarity']=score
        ranking.append(row)
    ranking.sort(key=lambda row:(-row['score'],row['candidate_id']))
    for rank,row in enumerate(ranking,1):row['rank']=rank
    for folder,hashes in before.items():
        if hashes!=(sha(Path(folder)/'raw.csv'),sha(Path(folder)/'metadata.json')):
            raise ValueError('Sample changed during comparison')
    return {'schema':'robonose.comparison.v2','task':'reference_comparison',
        'reference_id':request['reference_id'],'model_key':key,'model_id':selection['configuration'],
        'pipeline_fingerprint':selection['pipeline_fingerprint'],'model_backend':'BUNDLED_'+key.upper(),
        'metric':selection['metric'],'higher_is_better':True,'calibrated':False,'synthetic_prediction':False,
        'status':'RANKED' if ranking else 'UNAVAILABLE','ranking':ranking,'skipped_candidates':skipped,
        'reference_raw_sha256':query_info['raw_sha256'],'reference_warnings':query_info['warnings'],
        'reference_baseline':query_info['baseline_reference'],'embedding_dims':selection['vector_dims'],
        'runtime_smoothing':selection.get('runtime_smoothing','none'),
        'source_configuration':selection.get('source_configuration',selection['configuration']),
        'checkpoint_smoothing':'light3' if key=='v4' else None,
        'smoothing_provenance':'user_approved_replacement_not_training_parity' if key=='v4' else None,
        'environment':selection.get('environment',{}),'created_at':datetime.now(timezone.utc).isoformat()}


def run_ensemble(request):
    """One child/job, three member score tables, one common effective gallery."""
    from copy import deepcopy
    from .ensemble import MEMBERS, fuse, validate_profile
    from .comparison_models import sha
    from .rescnn64 import TrialResolver
    selection = request['selection']
    validate_profile(selection['profile'])
    resolver = TrialResolver(request['roots'])
    snapshots = {}; seen_hashes = set(); valid = []; skipped = []
    query_id = request['reference_id']
    for identifier in [query_id, *request['candidate_ids']]:
        try:
            folder = resolver.resolve(identifier)
            raw = (folder/'raw.csv').resolve(strict=True)
            meta = (folder/'metadata.json').resolve(strict=True)
            if not any(raw.is_relative_to(Path(root)) and meta.is_relative_to(Path(root)) for root in request['roots']):
                raise ValueError('Sample files outside permitted roots')
            metadata = json.loads(meta.read_text(encoding='utf-8-sig'))
            if metadata.get('trial_id') != identifier:
                raise ValueError('Resolved trial UUID mismatch')
            digest = sha(raw)
        except (OSError, ValueError, KeyError, UnicodeError) as exc:
            if identifier == query_id: raise
            skipped.append({'candidate_id': identifier, 'reason': str(exc), 'models': ['input']})
            continue
        if digest in seen_hashes or identifier in snapshots:
            raise ValueError('Duplicate trial UUID or raw hash in comparison')
        seen_hashes.add(digest)
        snapshots[identifier] = {'raw': str(raw), 'metadata': str(meta),
                                 'raw_sha256': digest, 'metadata_sha256': sha(meta),
                                 'mode': metadata.get('mode', 'UNKNOWN')}
        if identifier != query_id: valid.append(identifier)
    members = {}
    for m in MEMBERS:
        child_request = dict(request, selection=deepcopy(selection['members'][m]), candidate_ids=valid)
        members[m] = run(child_request)
    tables = {m: {r['candidate_id']: r for r in members[m]['ranking']} for m in MEMBERS}
    effective = set(valid).intersection(*(set(tables[m]) for m in MEMBERS))
    for identifier in valid:
        if identifier not in effective:
            reasons = {m: next((r['reason'] for r in members[m]['skipped_candidates'] if r['candidate_id']==identifier),
                               'No valid score') for m in MEMBERS if identifier not in tables[m]}
            skipped.append({'candidate_id': identifier, 'reason': json.dumps(reasons, ensure_ascii=False), 'models': list(reasons)})
    columns = {m: {i: tables[m][i]['score'] for i in sorted(effective)} for m in MEMBERS}
    result = fuse(columns, selection['profile'])
    for row in result['ranking']:
        i = row['candidate_id']
        row.update(raw_sha256=snapshots[i]['raw_sha256'], mode=snapshots[i]['mode'],
                   components={m: tables[m][i] for m in MEMBERS})
    for snapshot in snapshots.values():
        if sha(snapshot['raw']) != snapshot['raw_sha256'] or sha(snapshot['metadata']) != snapshot['metadata_sha256']:
            raise RuntimeError('Sample changed during ensemble comparison')
    effective_snapshots = {i: snapshots[i] for i in sorted(effective)}
    gallery_hash = hashlib.sha256(json.dumps(effective_snapshots, sort_keys=True).encode()).hexdigest()
    result.update(schema='robonose.comparison.ensemble.v1', task='reference_comparison',
                  reference_id=query_id, model_key=selection['model_key'], model_id=selection['configuration'],
                  pipeline_fingerprint=selection['pipeline_fingerprint'], model_backend='LATE_FUSION_REAL',
                  metric=selection['metric'], higher_is_better=True, calibrated=False,
                  normalization_fitted=False, synthetic_prediction=False, embedding_dims=None,
                  profile=selection['profile'], requested_gallery=request['candidate_ids'],
                  effective_gallery=sorted(effective), gallery_fingerprint=gallery_hash,
                  requested_count=len(request['candidate_ids']), used_count=len(effective),
                  skipped_candidates=skipped, input_snapshots=snapshots,
                  reference_raw_sha256=snapshots[query_id]['raw_sha256'],
                  reference_mode=snapshots[query_id]['mode'], members=members,
                  environment=selection.get('environment', {}),
                  created_at=datetime.now(timezone.utc).isoformat())
    return result


def run_legacy(request):
    from .comparison_models import sha
    from .rescnn64 import ResCNN64Predictor
    import torch
    torch.set_num_threads(1)
    model_dir=Path(request['legacy_dir'])
    for name,expected in request['legacy_files'].items():
        if sha(model_dir/name)!=expected:raise ValueError('Legacy artifact checksum mismatch')
    model=ResCNN64Predictor(model_dir,request['roots'])
    snapshots={};seen=set();valid=[];skipped=[]
    for identifier in [request['reference_id'],*request['candidate_ids']]:
        try:
            folder=model.resolver.resolve(identifier)
            raw=(folder/'raw.csv').resolve(strict=True);meta=(folder/'metadata.json').resolve(strict=True)
            if not any(raw.is_relative_to(Path(root)) and meta.is_relative_to(Path(root)) for root in request['roots']):
                raise ValueError('Sample files outside permitted roots')
            metadata=json.loads(meta.read_text(encoding='utf-8-sig'))
            if not metadata.get('export_finalized') or metadata.get('status')!='COMPLETE':raise ValueError('Sample not finalized')
            digest=sha(raw)
        except (OSError,ValueError,KeyError) as e:
            if identifier==request['reference_id']:raise
            skipped.append({'candidate_id':identifier,'reason':str(e)});continue
        if digest in seen:raise ValueError('Duplicate raw hash in comparison')
        seen.add(digest);snapshots[identifier]=(raw,meta,digest,sha(meta))
        if identifier!=request['reference_id']:valid.append(identifier)
    if valid:result=model.compare(request['reference_id'],valid)
    else:
        model._embedding(request['reference_id'])
        result={'schema':'robonose.prediction.v1','task':'reference_comparison','reference_id':request['reference_id'],
                'model_id':model.model_id,'model_backend':model.backend,'synthetic_prediction':False,
                'ranking':[],'reference_warnings':[],'skipped_candidates':[],'status':'UNAVAILABLE','embedding_dims':64}
    result['skipped_candidates']+=skipped
    for row in result['ranking']:
        row.update(score=row['similarity'],raw_sha256=snapshots[row['candidate_id']][2],baseline_reference='median_last_30_baseline')
    for raw,meta,digest,meta_hash in snapshots.values():
        if (digest,meta_hash)!=(sha(raw),sha(meta)):raise ValueError('Sample changed during comparison')
    result.update(model_key='legacy_rescnn64',metric='cosine',higher_is_better=True,calibrated=False,
        pipeline_fingerprint=request['selection']['pipeline_fingerprint'],reference_baseline='median_last_30_baseline',
        reference_raw_sha256=snapshots[request['reference_id']][2],runtime_smoothing='none')
    return result


if __name__=='__main__':
    try:
        result=run(json.load(sys.stdin))
        print(json.dumps(result,ensure_ascii=True,allow_nan=False))
    except Exception as e:
        print(type(e).__name__+': '+str(e),file=sys.stderr)
        raise SystemExit(2)
