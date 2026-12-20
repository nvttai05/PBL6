"""Isolated worker for the pinned Product model runtimes."""
import json
import math
from pathlib import Path
import sys


def score_f2(request):
    from dsrm import Matcher, load_trial, negative_rms

    matcher=Matcher()
    anchor,_=matcher._model('F2')
    def response(item):
        return load_trial(Path(item['raw_path']).parent).response(anchor,matcher.scale)
    query=response(request['query'])
    items=request['references']
    ranking=[]
    for item in items:
        try:
            score=negative_rms(query,response(item))
        except (ValueError,OSError,KeyError):
            continue
        ranking.append({'person_id':item['person_id'],'sample_id':item['id'],'score':score})
    if not ranking:
        return {'status':'UNAVAILABLE','reason':'F2_INPUT_INCOMPATIBLE'}
    ranking.sort(key=lambda row:(-row['score'],row['sample_id']))
    tied=len(ranking)>1 and math.isclose(ranking[0]['score'],ranking[1]['score'],rel_tol=1e-6,abs_tol=1e-7)
    return {'decision':'RANKED_ONLY','score_type':'dsrm_f2_negative_rms',
            'winner_person_id':None if tied else ranking[0]['person_id'],
            'candidates':ranking,'skipped_count':len(items)-len(ranking)}


def score_v6a(request):
    from coffee.predict_v6 import predict_file

    result=predict_file(request['query']['raw_path'],binary=False)
    if result['status']=='UNAVAILABLE':
        return {'status':'UNAVAILABLE','reason':'V6A_INPUT_INCOMPATIBLE'}
    decisions={'COFFEE':'DETECTED','NO_COFFEE':'NOT_DETECTED','UNCERTAIN':'UNCERTAIN'}
    return {**result,'source_decision':result['decision'],'decision':decisions[result['decision']]}


def distinct_trials(trials):
    if len({(t.quality.session,t.boot) for t in trials})!=1:
        raise ValueError('Mẫu đăng ký khác phiên hoặc khác lần khởi động ESP32')
    if any(len({getattr(t.quality,k) for t in trials})!=len(trials) for k in ('uid','sha')) or len({t.signal_id for t in trials})!=len(trials):
        raise ValueError('Trùng mẫu đăng ký')


def fixed_j3(refs,cal):
    """Prepare the native matcher from fixed references without L2 selection."""
    from j3.session import PairwiseAdaptiveMatcher, clean, sha, quality_info

    trials=list(refs.values())
    distinct_trials(trials)
    model=PairwiseAdaptiveMatcher(cal,mode='only_time')
    model.enroll([dict(person=person,sid=t.quality.session,id=t.quality.uid,sha=t.quality.sha,
                       signals=t.signals) for person,t in refs.items()])
    body=clean(dict(version=1,segments=cal['windows'],calibration=sha(cal),
                    session=trials[0].quality.session,boot=trials[0].boot,cutoff=max(t.end for t in trials),
                    ids=[t.quality.uid for t in trials],raw_hashes=[t.quality.sha for t in trials],
                    signals_used=[t.signal_id for t in trials],
                    selected={person:quality_info(t) for person,t in refs.items()},state=model.state))
    return dict(body=body,checksum=sha(body))


def score_j3(request):
    from j3.quality import separate
    from j3.session import calibration, load, predict, quality_info

    def read(item):
        try:
            trial=load(item['folder'])
        except (ValueError,KeyError,OSError) as exc:
            raise ValueError('Mẫu không đạt điều kiện dữ liệu J3/L2 (nhịp, pha hoặc ADC)') from exc
        if trial.quality.sha!=item['sha'] or trial.quality.uid!=item['trial']:
            raise ValueError('Dữ liệu không khớp mã mẫu đã lưu')
        return trial
    try:
        if request['operation']=='suggest':
            banks={person:[read(item) for item in group] for person,group in request['banks'].items()}
            pool=[t for bank in banks.values() for t in bank]
            distinct_trials(pool)
            selected,similarity,method=separate([[t.quality for t in bank] for bank in banks.values()],details=True)
            by_id={t.quality.uid:t for t in pool}
            return {'selected':{person:quality_info(by_id[v.uid]) for person,v in zip(banks,selected)},
                    'max_similarity':similarity,'selection':method}
        cal=calibration(55)
        refs={item['person']:read(item) for item in request['references']}
        result=predict(fixed_j3(refs,cal),cal,read(request['query']))
    except ValueError as err:
        return {'status':'UNAVAILABLE','reason':'J3_INPUT_INCOMPATIBLE','message':str(err)}
    tie=result['rule']=='hash'
    return {'decision':'UNCERTAIN' if tie else 'RANKED_ONLY',
            'winner_person_id':None if tie else result['winner'],
            'score_type':'j3_pairwise_votes','j3':result,
            'candidates':[{'person_id':person,'votes':votes} for person,votes in result['votes'].items()]}


if __name__ == '__main__':
    try:
        sys.path.insert(0,str(Path(sys.argv[1])))
        request=json.load(sys.stdin)
        scorer={'f2':score_f2,'v6a':score_v6a,'j3':score_j3}[request['model']]
        print(json.dumps(scorer(request),allow_nan=False))
    except (ValueError,OSError,KeyError,RuntimeError,ImportError,TypeError):
        print(json.dumps({'status':'UNAVAILABLE','reason':'MODEL_OR_INPUT_INCOMPATIBLE'}))
