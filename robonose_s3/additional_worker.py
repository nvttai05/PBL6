"""Standalone isolated entry point: never import the acquisition package here."""
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from datetime import datetime, timezone


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify(item):
    root=Path(item['root']).resolve()
    for name,expected in item['files'].items():
        target=(root/name).resolve(strict=True)
        if not target.is_relative_to(root) or sha(target)!=expected:raise ValueError('Bundle checksum changed: '+name)
    if sha(__file__)!=item['worker_sha256']:raise ValueError('Worker changed')
    return root


def load_family(item,root):
    family=item['family']
    if family=='fixed':os.chdir(root/'_engine')
    sys.path.insert(0,str(root/'_engine' if family=='fixed' else root))
    if family=='dsrm':
        from dsrm import Matcher,load_trial,negative_rms
        return Matcher(),load_trial,negative_rms
    if family=='coffee':
        from coffee.predict_v6 import predict_file as v6
        from coffee.predict_v5 import predict_file as v5
        from coffee.predict_v4 import predict_file as v4
        return {'v6a':v6,'v5':v5,'v4':v4}
    import torch
    torch.set_num_threads(1)
    from models_v5.final import MODEL_DIR
    from robonose_s3.rescnn64 import ResCNN64Predictor
    from scripts.compare_ensemble_trials import compare_fixed_pairs
    state=torch.load(root/'model/fixed_z_pairwise.pt',map_location='cpu',weights_only=True)
    if tuple(state['preset']['weights'])!=(.08,.66,.26) or state['preset']['normalization']!='fixed_zscore':raise ValueError('Unexpected fixed preset')
    return MODEL_DIR,ResCNN64Predictor,compare_fixed_pairs


def run(request,loaded=None):
    item=request['selection'];root=verify(item);family=loaded or load_family(item,root)
    if request.get('preflight'):return {'status':'READY'}
    query=request['reference_id'];candidates=request['candidate_ids'];snapshots={};skipped=[];folders={};seen=set();modes={};synthetic={}
    for uid in [query,*candidates]:
        try:
            if uid not in request['paths']:raise ValueError(request.get('resolution_errors',{}).get(uid,'Sample not found'))
            folder=Path(request['paths'][uid]).resolve(strict=True)
            raw=(folder/'raw.csv').resolve(strict=True);meta=(folder/'metadata.json').resolve(strict=True)
            if not any(all(p.is_relative_to(Path(r).resolve()) for p in (raw,meta)) for r in request['roots']):raise ValueError('Input outside allowed roots')
            md=json.loads(meta.read_text(encoding='utf-8-sig'))
            if md.get('schema')!='robonose.dataset.v1' or md.get('trial_id')!=uid or md.get('status')!='COMPLETE' or not md.get('export_finalized'):raise ValueError('Expected finalized COMPLETE trial UUID')
            hashes=[sha(raw),sha(meta)]
            if hashes[0] in seen:raise ValueError('Duplicate raw or self comparison')
            # DSRM validates cadence/flags itself; enforce installed S3 profile at boundary.
            if item['family']=='dsrm':
                if md.get('mode') not in ('HARDWARE','SIMULATED','EMULATED'):raise ValueError('Unknown DSRM acquisition mode')
                cfg=md.get('config',{});device=cfg.get('device_configuration',cfg)
                if device.get('profile_id')!='s3_bringup_300_100_t2h2p4.v1':raise ValueError('Incompatible DSRM device profile')
                with raw.open(encoding='utf-8-sig',newline='') as f:
                    phases=[r for r in csv.DictReader(f) if r.get('phase') in ('BASELINE','EXPOSURE')]
                if any(r.get('air_path_commanded')!='SAMPLE' for r in phases):raise ValueError('DSRM requires SAMPLE route')
            seen.add(hashes[0]);snapshots[uid]={'raw_sha256':hashes[0],'metadata_sha256':hashes[1]};folders[uid]=folder;modes[uid]=md.get('mode');synthetic[uid]=bool(md.get('synthetic_input'))
        except (OSError,ValueError,KeyError) as exc:
            if uid==query:raise
            skipped.append({'candidate_id':uid,'reason':str(exc)})
    ranking=[];extra={}
    if item['family']=='coffee':
        predictions={}
        for name,predict in family.items():
            try:
                out=predict(folders[query]/'raw.csv',binary=False)
                if out.get('trial_id') not in (None,query):raise ValueError('Raw trial UUID differs from selected sample')
                if 'decision' not in out:out['decision']='COFFEE' if out.get('has_coffee') is True else 'NO_COFFEE' if out.get('has_coffee') is False else out['status']
                predictions[name]=out
            except Exception as exc:predictions[name]={'status':'UNAVAILABLE','decision':'UNAVAILABLE','reason':str(exc),'has_coffee':None}
        result={'schema':'robonose.coffee.multi.v1','task':'coffee_models','query_id':query,'predictions':predictions,'status':'COMPLETED'}
    else:
        if item['family']=='dsrm':
            matcher,load_trial,negative_rms=family;method=item['model_key'].split('_')[1].upper()
            anchor,model_hash=matcher._model(method)
            q=load_trial(folders[query]);qv=q.response(anchor,matcher.scale);fallback={query:q.pre30_fallback}
            for order,uid in enumerate(candidates,1):
                if uid not in folders:continue
                try:
                    t=load_trial(folders[uid]);score=negative_rms(qv,t.response(anchor,matcher.scale));fallback[uid]=t.pre30_fallback
                    ranking.append({'candidate_id':uid,'input_order':order,'score':score})
                except (OSError,ValueError,ArithmeticError,csv.Error) as exc:skipped.append({'candidate_id':uid,'reason':str(exc)})
            extra={'pre30_fallback':fallback,'model_sha256':model_hash,'artifact_sha256':matcher.artifact_sha256,'method':method}
        else:
            model_dir,Encoder,compare=family
            encoder=Encoder(model_dir,list(dict.fromkeys(p.parent for p in folders.values())))
            ids=[u for u in candidates if u in folders]
            if ids:
                out=compare(root/'model/fixed_z_pairwise.pt',query,ids,encoder,resolve_trial=folders.__getitem__)
                ranking=out['pairs'];skipped+=out['skipped_candidates'];extra={'weights':out['weights'],'reference_warnings':out['reference_warnings']}
        scores={r['candidate_id']:r['score'] for r in ranking}
        if any(not math.isfinite(v) for v in scores.values()):raise ValueError('Nonfinite score')
        ordered=sorted(ranking,key=lambda r:(-r['score'],r['candidate_id']))
        for row in ordered:row['input_order']=candidates.index(row['candidate_id'])+1
        groups=[]
        for row in ordered:
            if not groups or abs(row['score']-groups[-1][0]['score'])>1e-7+1e-6*max(abs(row['score']),abs(groups[-1][0]['score'])):groups.append([])
            groups[-1].append(row)
        offset=0
        for group in groups:
            rank=offset+1+(len(group)-1)/2
            for row in group:row['rank']=rank
            offset+=len(group)
        result={'schema':'robonose.comparison.additional.v1','task':'reference_comparison','reference_id':query,
            'ranking':ordered,'skipped_candidates':skipped,'status':'RESEARCH_ONLY_UNCALIBRATED' if ordered else 'UNAVAILABLE',
            'decision':None,'identity_decision':None,'unknown_calibrated':False,
            'winner_id':groups[0][0]['candidate_id'] if groups and len(groups[0])==1 else None,
            'top_tied_ids':[r['candidate_id'] for r in groups[0]] if groups and len(groups[0])>1 else [],
            'margin':ordered[0]['score']-ordered[1]['score'] if len(ordered)>1 else None,
            'requested_count':len(candidates),'used_count':len(ranking),'effective_gallery':list(scores),**extra}
    for uid,snapshot in snapshots.items():
        if [sha(folders[uid]/n) for n in ('raw.csv','metadata.json')]!=list(snapshot.values()):raise ValueError('Input changed during scoring')
    verify(item)
    return {**result,'requested_gallery':candidates,'input_snapshots':snapshots,'model_key':item['model_key'],
        'model_id':item['configuration'],'pipeline_fingerprint':item['pipeline_fingerprint'],
        'runtime_provenance':item['runtime_provenance'],'metric':item['metric'],'higher_is_better':True,
        'calibrated':False,'synthetic_prediction':False,'input_mode':modes[query],'input_modes':modes,'synthetic_input':any(synthetic.values()),
        'created_at':datetime.now(timezone.utc).isoformat()}


if __name__=='__main__':
    try:
        request=json.load(sys.stdin);request['preflight']='--preflight' in sys.argv
        if request.get('selections'):
            first=request['selections'][0]
            loaded=load_family(first,verify(first))
            matcher,loader,metric=loaded;cache={}
            def cached_loader(folder):
                if folder not in cache:cache[folder]=loader(folder)
                return cache[folder]
            result={s['model_key']:run(dict(request,selection=s),(matcher,cached_loader,metric)) for s in request['selections']}
        else:result=run(request)
        print(json.dumps(result,allow_nan=False,ensure_ascii=True))
    except Exception as exc:
        print(type(exc).__name__+': '+str(exc),file=sys.stderr);raise SystemExit(2)
