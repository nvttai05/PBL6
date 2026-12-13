"""User-approved reconstruction of documented Z+BME, NOT original-runtime parity."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import statistics

from .ensemble import MEMBERS, groups, ranks, close

PROVENANCE = 'USER_APPROVED_RECONSTRUCTION_NOT_ORIGINAL_PARITY'
POLICY = 'documented_z_bme_midrank_atol1e-7_rtol1e-6.v1'


def combine(columns, weights, fixed=None, features=None, cnn_scores=None):
    ids=set(columns['v3'])
    if any(set(columns[m])!=ids for m in MEMBERS):raise ValueError('Common gallery required')
    if len(weights)!=3 or any(not math.isfinite(w) or w<0 for w in weights) or not math.isclose(sum(weights),1.):
        raise ValueError('Invalid handoff weights')
    if any(not math.isfinite(v) for m in MEMBERS for v in columns[m].values()):raise ValueError('Nonfinite scores')
    normalized={};stats={}
    for index,m in enumerate(MEMBERS):
        values=list(columns[m].values())
        mu,sigma=(float(fixed[0][index]),float(fixed[1][index])) if fixed else (statistics.mean(values),statistics.pstdev(values)) if values else (0.,0.)
        if not math.isfinite(mu) or not math.isfinite(sigma) or sigma<0:raise ValueError('Invalid normalization')
        if fixed and sigma<=1e-7:raise ValueError('Degenerate fixed scaler')
        stats[m]={'mean':mu,'std':sigma}
        normalized[m]={i:(columns[m][i]-mu)/sigma if not close(sigma,0.) else 0. for i in ids}
    base={i:sum(w*normalized[m][i] for w,m in zip(weights,MEMBERS)) for i in ids}
    final=dict(base);diag={'applied':False,'reason':'NEAR_REFERENCE_UNAVAILABLE','eligible_ids':[]}
    if features is not None and cnn_scores is not None:
        eligible=set(features).intersection(cnn_scores).intersection(ids)
        diag['eligible_ids']=sorted(eligible)
        diag['reason']='INSUFFICIENT_NEAR_CANDIDATES'
        if len(eligible)>=2:
            distances={i:sum(features[i]) for i in eligible}
            # Gas BME is channel4. RH (channel5) is retained.
            without={i:max(0.,distances[i]-features[i][4]) for i in eligible}
            cnn=groups({i:cnn_scores[i] for i in eligible})[0]
            all_top=groups({i:-distances[i] for i in eligible})[0]
            no_top=groups({i:-without[i] for i in eligible})[0]
            diag.update(cnn_top=cnn,f36_top=all_top,without_gas_bme_top=no_top,
                        channel_squared_distances=features,reason='TIED_OR_NO_BME_AGREEMENT')
            if len(cnn)==len(all_top)==len(no_top)==1 and cnn==all_top and cnn!=no_top:
                promoted=cnn[0];original_top=groups(base)[0]
                diag.update(reason='ALREADY_UNIQUE_TOP',promoted_id=promoted)
                if original_top!=[promoted]:
                    bump=1e-5*max(1.,abs(max(base.values())))
                    final[promoted]=max(base.values())+bump
                    diag.update(applied=True,reason='DOCUMENTED_BME_PROMOTION',epsilon=bump)
    base_ranks=ranks(base);final_ranks=ranks(final)
    top=groups(final)[0] if ids else []
    ranking=[{'candidate_id':i,'rank':final_ranks[i],'score':final[i],'base_score':base[i],
              'base_rank':base_ranks[i],'final_score':final[i],
              'component_scores':{m:columns[m][i] for m in MEMBERS},
              'normalized_scores':{m:normalized[m][i] for m in MEMBERS},
              'contributions':{m:w*normalized[m][i] for w,m in zip(weights,MEMBERS)}}
             for i in sorted(ids,key=lambda i:(-final[i],i))]
    return {'ranking':ranking,'status':'TIED' if len(top)>1 else 'RANKED' if top else 'UNAVAILABLE',
            'winner_id':top[0] if len(top)==1 else None,'top_tied_ids':top if len(top)>1 else [],
            'normalization_parameters':stats,'bme_diagnostics':diag}


def run_reconstructed(request):
    import torch
    import numpy as np
    from .comparison_models import ROOT, sha
    from .comparison_worker import run
    from .rescnn64 import TrialResolver
    selection=request['selection'];manifest=request['handoff']
    root=(ROOT/manifest['root']).resolve()
    for name,expected in manifest['files'].items():
        target=(root/name).resolve()
        if not target.is_relative_to(root) or sha(target)!=expected:raise ValueError('Handoff checksum mismatch')
    state=torch.load(root/selection['checkpoint'],map_location='cpu',weights_only=True)
    if state.get('schema')!=1:raise ValueError('Unsupported handoff schema')
    bundle=Path(request['bundle'])
    base_paths={'model.pt':'shared_rescnn64/model.pt','model.json':'shared_rescnn64/model.json',
                'identity_corrector.pt':'01_V3/identity_corrector.pt','identity_ensemble.pt':'02_V4/identity_ensemble.pt'}
    for name,expected_hash in state['base_sha256'].items():
        role=name.replace('\\','/').split('/')[-1]
        if role not in base_paths or sha(bundle/base_paths[role])!=expected_hash:
            raise ValueError('Handoff base artifact mismatch: '+role)
    fixed_mode=selection['model_key']=='handoff_fixed_z_bme'
    expected=(.08,.66,.26) if fixed_mode else (.15,.57,.28)
    if tuple(state['preset']['weights'])!=expected:raise ValueError('Unexpected preset weights')
    cache=request.get('_cache')
    if cache is None:cache={'models':{},'vectors':{},'stats':{'model_loads':{},'encoded_trials':{},'vector_cache_hits':0}}
    work=dict(request,_cache=cache)
    members={m:run(dict(work,selection=selection['members'][m])) for m in MEMBERS}
    for index,m in enumerate(MEMBERS):
        member=selection['members'][m]
        model=cache['models'][(member['model_key'],member['pipeline_fingerprint'])]
        alignment=model.preprocessor.params['alignment']
        if not np.array_equal(np.asarray(state['fronts'][index]['alignment']),
                              np.asarray([alignment[k] for k in ('source_median','gain','target_median')])):
            raise ValueError('Reconstructed front alignment mismatch: '+m)
        if m=='features36' and (state['fronts'][index]['center']!=model.preprocessor.params['feature_center']
                               or state['fronts'][index]['scale']!=model.preprocessor.params['feature_scale']):
            raise ValueError('Reconstructed feature scaler mismatch')
    tables={m:{r['candidate_id']:r for r in members[m]['ranking']} for m in MEMBERS}
    effective=sorted(set(request['candidate_ids']).intersection(*(set(tables[m]) for m in MEMBERS)))
    columns={m:{i:tables[m][i]['score'] for i in effective} for m in MEMBERS}
    resolver=TrialResolver(request['roots']);fsel=selection['members']['features36']
    vsel=selection['members']['v3'];cnn=cache['models'][('v3',vsel['pipeline_fingerprint'])].cnn
    snapshots={};near={};fvectors={}
    for identifier in [request['reference_id'],*request['candidate_ids']]:
        # Capture every successfully encoded input, including candidates rejected by another member.
        try:folder=resolver.resolve(identifier)
        except (OSError,ValueError):
            if identifier==request['reference_id']:raise
            continue
        key=(('features36',fsel['pipeline_fingerprint']),str(folder))
        if key not in cache['vectors']:continue
        vector,info,hashes=cache['vectors'][key]
        snapshots[identifier]={'folder':str(folder),'raw_sha256':hashes[0],'metadata_sha256':hashes[1]}
        if info['baseline_reference']!='median_30_seconds_before_exposure':continue
        fvectors[identifier]=vector
        near_cache=cache.setdefault('near_vectors',{})
        if key not in near_cache:
            tensor=cache['prepared'][key]['model_input']
            with torch.inference_mode():near_cache[key]=cnn.encode(torch.from_numpy(tensor[None]))[0]
            counts=cache['stats']['encoded_trials'];counts['near_cnn']=counts.get('near_cnn',0)+1
        near[identifier]=near_cache[key]
    q=request['reference_id'];features=None;cnn_scores=None
    if q in near:
        eligible=[i for i in effective if i in near]
        features={i:(fvectors[q]-fvectors[i]).square().reshape(6,6).sum(-1).tolist() for i in eligible}
        cnn_scores={i:float(torch.dot(near[q],near[i]).clamp(-1,1)) for i in eligible}
    result=combine(columns,expected,state['fixed'] if fixed_mode else None,features,cnn_scores)
    for row in result['ranking']:
        row['components']={m:tables[m][row['candidate_id']] for m in MEMBERS}
    for snap in snapshots.values():
        if sha(Path(snap['folder'])/'raw.csv')!=snap['raw_sha256'] or sha(Path(snap['folder'])/'metadata.json')!=snap['metadata_sha256']:
            raise RuntimeError('Input changed during reconstructed BME')
    skipped=[{'candidate_id':i,'reason':json.dumps({m:next((r['reason'] for r in members[m]['skipped_candidates'] if r['candidate_id']==i),'No valid score') for m in MEMBERS if i not in tables[m]},ensure_ascii=False)} for i in request['candidate_ids'] if i not in effective]
    result.update(schema='robonose.comparison.reconstructed_bme.v1',task='reference_comparison',
        reference_id=q,model_key=selection['model_key'],model_id=selection['configuration'],
        pipeline_fingerprint=selection['pipeline_fingerprint'],model_backend='RECONSTRUCTED_BME_REAL_WEIGHTS',
        runtime_provenance=PROVENANCE,original_runtime_parity=False,experimental=True,
        metric='reconstructed_z_bme',higher_is_better=True,weights=dict(zip(MEMBERS,expected)),calibrated=False,
        normalization_fitted=fixed_mode,synthetic_prediction=False,embedding_dims=None,
        members=members,reference_raw_sha256=members['features36']['reference_raw_sha256'],
        input_snapshots=snapshots,
        reference_baseline=members['features36']['reference_baseline'],runtime_smoothing='v4_unfiltered',
        effective_gallery=effective,requested_count=len(request['candidate_ids']),used_count=len(effective),
        skipped_candidates=skipped,tie_policy=POLICY,
        warnings=['RECONSTRUCTED_NOT_ORIGINAL_PARITY']+(['INSUFFICIENT_COMPETITION'] if len(effective)==1 else []),
        created_at=datetime.now(timezone.utc).isoformat())
    return result
