"""Isolated worker for the pinned DSRM F2 and Coffee V6A runtimes."""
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


def score_j3(request):
    from j3.session import calibration, enroll, load, predict

    cal=calibration(55)
    def read(item):
        trial=load(item['folder'])
        if trial.quality.sha!=item['sha'] or trial.quality.uid!=item['trial']:
            raise ValueError('Dữ liệu J3 không khớp mã mẫu đã lưu')
        return trial
    try:
        if request['operation']=='enroll':
            return {'record':enroll({person:[read(item) for item in group]
                                     for person,group in request['banks'].items()},cal)}
        result=predict(request['record'],cal,read(request['query']))
    except (ValueError, KeyError) as err:
        message=str(err)
        if any('/' in part or chr(92) in part for part in message.split()):
            message='Mẫu J3 sai điều kiện dữ liệu thô (nhịp, pha hoặc chất lượng ADC)'
        return {'status':'UNAVAILABLE','reason':'J3_INPUT_INCOMPATIBLE','message':message}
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
