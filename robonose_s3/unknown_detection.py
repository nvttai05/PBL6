"""Experimental post-scoring decisions, independent of frozen model bundles."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
VARIANTS=('score_only','score_margin')


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(config,variant='score_margin'):
    if variant not in VARIANTS:raise ValueError('Unknown decision variant')
    path=ROOT/config.get('unknown_profiles','configs/dev_unknown_profiles.json')
    document=json.loads(path.read_text(encoding='utf-8'))
    if document.get('schema')!='robonose.dev.unknown.profiles.v1':raise ValueError('Invalid unknown profiles')
    value={'variant':variant,'profiles':document['profiles'],'calibration':document['calibration'],
           'profiles_sha256':digest(path),'decision_source_sha256':digest(__file__)}
    for profile in value['profiles'].values():
        for name in VARIANTS:
            rule=profile['variants'][name]
            if not math.isfinite(rule['score_threshold']):raise ValueError('Nonfinite score threshold')
            margin=rule['margin_threshold']
            if (name=='score_only' and margin is not None) or (name=='score_margin' and (not isinstance(margin,(float,int)) or not math.isfinite(margin) or margin<0)):
                raise ValueError('Invalid margin threshold')
    value['fingerprint']=hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
    return value


def decide(scores,rule,*,tied=False):
    """Return a candidate index only when both gates and unique top pass."""
    if not scores or any(not math.isfinite(s) for s in scores):return None,'NO_VALID_SCORES'
    order=sorted(range(len(scores)),key=lambda i:-scores[i])
    best=scores[order[0]];margin=best-scores[order[1]] if len(order)>1 else None
    if best<rule['score_threshold']:return None,'BELOW_SCORE_THRESHOLD'
    if tied:return None,'TOP_TIE'
    cutoff=rule['margin_threshold']
    if cutoff is not None and margin is None:return None,'INSUFFICIENT_CANDIDATES_FOR_MARGIN'
    if cutoff is not None and margin<cutoff:return None,'BELOW_MARGIN_THRESHOLD'
    return order[0],'THRESHOLDS_ACCEPTED'


def evaluate(result,policy):
    """Attach a separate research decision; preserve original scores and ranking."""
    key=result['model_key'];profile=policy['profiles'].get(key);variant=policy['variant']
    rows=result.get('ranking',[])
    common={'experimental':True,'independently_validated':False,'unknown_calibrated':False,
            'model_key':key,'variant':variant,'policy_fingerprint':policy['fingerprint'],
            'gallery_size':len(rows),'calibration_gallery_size':3,
            'gallery_scope_note':'Relative to the selected valid gallery only; demo calibration used three references.',
            'candidate_id':None,'is_unknown':None,'visible_ranking':[]}
    if not profile:return {**common,'decision':'UNCONFIGURED','reason':'NO_MODEL_SPECIFIC_THRESHOLD'}
    rule=profile['variants'][variant]
    common.update(score_threshold=rule['score_threshold'],margin_threshold=rule['margin_threshold'],
                  calibration_metrics=rule['metrics'],calibration=policy['calibration'])
    if result.get('model_sha256')!=profile['model_sha256'] or result.get('artifact_sha256')!=policy['calibration']['artifact_sha256']:
        return {**common,'decision':'UNAVAILABLE','reason':'CALIBRATION_MODEL_MISMATCH'}
    if not rows:return {**common,'decision':'UNAVAILABLE','reason':'NO_VALID_SCORES'}
    scores=[float(r.get('score',r.get('similarity'))) for r in rows]
    ordered=sorted(scores,reverse=True)
    margin=ordered[0]-ordered[1] if len(ordered)>1 else None
    tied=bool(result.get('top_tied_ids')) or (margin is not None and margin<=1e-7+1e-6*max(abs(ordered[0]),abs(ordered[1])))
    index,reason=decide(scores,rule,tied=tied)
    common.update(best_score=ordered[0],margin=margin)
    if reason in ('NO_VALID_SCORES','INSUFFICIENT_CANDIDATES_FOR_MARGIN'):
        return {**common,'decision':'INCONCLUSIVE','reason':reason}
    matched=index is not None
    return {**common,'decision':'POSSIBLE_MATCH' if matched else 'UNKNOWN','reason':reason,
            'is_unknown':not matched,'candidate_id':rows[index]['candidate_id'] if matched else None,
            'visible_ranking':deepcopy(rows) if matched else []}


def apply(result,policy):
    result['unknown_detection_requested']=True
    result['unknown_policy_fingerprint']=policy['fingerprint']
    if result['model_key']=='multi_pipeline':
        for row in result['rows']:row['result']['unknown_detection']=evaluate(row['result'],policy)
    else:result['unknown_detection']=evaluate(result,policy)
    return result
