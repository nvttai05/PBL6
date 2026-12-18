"""Pinned research bundles, kept outside the acquisition and Product runtimes."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
IDENTITY=('dsrm_d1','dsrm_d3','dsrm_f2','fixed_pairwise_082666')
COFFEE='coffee_top3'
NAMES={'dsrm_d1':'DSRM D1 · Mean30','dsrm_d3':'DSRM D3 · Pre30','dsrm_f2':'DSRM F2 · Midpoint',
       'fixed_pairwise_082666':'Fixed Pairwise · 8/66/26'}


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def selection(config,key):
    path=ROOT/config.get('additional_models','configs/dev_additional_models.json')
    cfg=json.loads(path.read_text(encoding='utf-8'))
    family='coffee' if key==COFFEE else 'fixed' if key=='fixed_pairwise_082666' else 'dsrm'
    spec=cfg[family];root=(ROOT/spec['root']).resolve()
    manifest_path=(ROOT/spec['manifest']).resolve()
    files=json.loads(manifest_path.read_text(encoding='utf-8'))
    for name,expected in files.items():
        target=(root/name).resolve()
        if not target.is_relative_to(root) or digest(target)!=expected:raise ValueError('Bundle checksum mismatch: '+name)
    value={'model_key':key,'family':family,'root':str(root),'files':files,
           'worker_sha256':digest(Path(__file__).with_name('additional_worker.py')),
           'adapter_sha256':digest(__file__),'manifest_sha256':digest(manifest_path)}
    fingerprint=hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
    return {**value,'pipeline_fingerprint':fingerprint,'configuration':key+'.handoff.v1',
            'display_name':NAMES.get(key,'Coffee V6A / V5 / V4'),'metric':'fixed_zscore' if family=='fixed' else 'logit' if family=='coffee' else 'negative_rms',
            'status':'AVAILABLE_UNLOADED','calibrated':False,'unknown_calibrated':False,'synthetic_prediction':False,
            'runtime_provenance':'ORIGINAL_BUNDLE_PAIRWISE_ADAPTER_N' if family=='dsrm' else 'ORIGINAL_BUNDLE_RUNTIME',
            'reconstruction_note':'Điểm từng cặp cố định; chưa hiệu chuẩn người lạ.'}


def entries(config,python):
    items={};checked={}
    for key in (*IDENTITY,COFFEE):
        try:
            item=selection(config,key)
            if item['family'] not in checked:
                r=subprocess.run([str(python),'-B',str(ROOT/'robonose_s3/additional_worker.py'),'--preflight'],
                    input=json.dumps({'selection':item}),capture_output=True,text=True,timeout=35,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                checked[item['family']]=None if r.returncode==0 else r.stderr[-1200:]
            if checked[item['family']]:raise ValueError(checked[item['family']])
        except (OSError,ValueError,KeyError,TypeError,subprocess.TimeoutExpired) as exc:
            item={'model_key':key,'display_name':NAMES.get(key,'Coffee V6A / V5 / V4'),
                  'status':'UNAVAILABLE','reason':str(exc)}
        items[key]=item
    return items


def invoke(request,selections=None):
    """Resolve with the core resolver before entering an isolated bundle process."""
    from .rescnn64 import TrialResolver
    resolver=TrialResolver(request['roots']);paths={};errors={}
    for uid in [request['reference_id'],*request['candidate_ids']]:
        try:paths[uid]=str(resolver.resolve(uid))
        except (OSError,ValueError) as exc:
            if uid==request['reference_id']:raise
            errors[uid]=str(exc)
    payload={k:v for k,v in request.items() if not k.startswith('_')}
    payload.update(paths=paths,resolution_errors=errors)
    if selections:payload['selections']=selections
    r=subprocess.run([sys.executable,'-B',str(ROOT/'robonose_s3/additional_worker.py')],
        input=json.dumps(payload),capture_output=True,text=True,timeout=240,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if r.returncode:raise ValueError(r.stderr[-1800:] or 'Additional worker failed')
    return json.loads(r.stdout)
