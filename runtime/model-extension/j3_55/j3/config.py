import hashlib
from itertools import combinations
import json
import numpy as np

DAYS = {4:'1c932472',18:'ed12c153',19:'8ab7c99e'}
CHANNELS = ['A0','A1','A2','A3','Gas','RH']
GROUPS = ['amp','time','kin','rel']
CONFIG = dict(version='J3-1.0', profile='s3_bringup_300_100_t2h2p4.v1',
              groups=GROUPS, channels=CHANNELS, sessions=DAYS, dev=[1,2,3],
              separation=.5, floor=.2, shrinkage=3, min_count=5, eps=1e-12)


def pairs_for(count):
    return combinations(range(count),2)


def clean(a):
    if isinstance(a,np.ndarray):
        return clean(a.tolist())
    if isinstance(a,dict):
        return {str(k):clean(v) for k,v in a.items()}
    if isinstance(a,(list,tuple)):
        return [clean(v) for v in a]
    if isinstance(a,np.generic):
        return clean(a.item())
    return None if isinstance(a,float) and not np.isfinite(a) else a


def dump(x):
    return json.dumps(clean(x),sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':'))


def save(p,x):
    p.write_text(dump(x),encoding='utf8')


def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))


def sha(x):
    return hashlib.sha256(x if isinstance(x,bytes) else dump(x).encode()).hexdigest()
