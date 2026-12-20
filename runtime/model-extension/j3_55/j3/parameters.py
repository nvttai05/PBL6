"""Construct J3 only_time parameters from shared calibrated intervals."""
from functools import lru_cache
import json
from pathlib import Path
from .calibration import boundaries
from .config import CHANNELS, CONFIG, sha


@lru_cache(maxsize=1)
def _model():
    path=Path(__file__).resolve().parents[1]/'model'/'J3.json'
    model=json.loads(path.read_bytes())
    if model['sha256']!=sha(model['intervals']) or model['config']!=sha(CONFIG):
        raise ValueError('Không khớp tham số J3. Hãy giải nén lại gói gốc.')
    return model


def calibration(count):
    if type(count) is not int or not 6 <= count <= 120:
        raise ValueError('SO_DOAN ở dòng đầu run.py phải là số nguyên từ 6 đến 120.')
    model=_model()
    cuts=boundaries(count).tolist()
    columns=[]
    params=[]
    for channel in range(5):
        for a,b in zip(cuts,cuts[1:]):
            columns.append(dict(group='time',ids=[channel],name=f'{CHANNELS[channel]}.t{a}',window=[a,b]))
            params.append(model['intervals'][f'{a}:{b}'][channel])
    center,scale,method,r=map(list,zip(*params))
    return dict(windows=count,n=5,columns=columns,center=center,scale=scale,
                method=method,r=r,config=model['config'])
