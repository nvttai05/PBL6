"""Portable one-shot enrollment. No training or update with query labels."""
import csv
from dataclasses import dataclass
from pathlib import Path
import json
import math
import numpy as np

from .config import CONFIG, PAIRS, clean, sha
from .pairwise_model import PairwiseAdaptiveMatcher
from .quality import Sample, extract, separate, THRESHOLD
from .signals import validity

BASE = Path(__file__).resolve().parents[1]
KEYS = [(k+'_voltage_v', k) for k in ('tgs2602', 'mq3_1', 'mq135_2', 'mq3_2')]
KEYS.append(('gas_resistance_ohm', 'gas'))


def read_json(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))


def settings():
    count = read_json(BASE/'CAU_HINH.json')['SO_DOAN']
    if type(count) is not int or not 6 <= count <= 120:
        raise ValueError('SO_DOAN phải là số nguyên từ 6 đến 120.')
    return count


def calibration(count):
    if type(count) is not int or not 6 <= count <= 120:
        raise ValueError('Số đoạn không hợp lệ.')
    path = BASE/'models'/f'J3_{count:03}.json'
    blob = path.read_bytes()
    if sha(blob) != read_json(BASE/'models'/'SHA256.json')[path.name]:
        raise ValueError('Tệp tham số bị thay đổi. Giải nén lại gói bàn giao.')
    cal = json.loads(blob)
    if cal['windows'] != count or len(cal['columns']) != count*5 or cal['n'] != 5:
        raise ValueError('Sai kích thước tham số.')
    return cal


@dataclass
class Trial:
    quality: Sample
    signals: tuple
    boot: str
    start: float
    end: float
    signal_id: str


def from_arrays(b, e, sid, uid, raw_sha, boot, start, end):
    # Matrices are time by channel, analog in mV and gas in ohms.
    if not all((sid,uid,boot)) or not (math.isfinite(start) and math.isfinite(end) and end>start):
        raise ValueError('Thiếu ID hoặc mốc thời gian không hợp lệ.')
    def logged(a):
        x=a.copy()
        if (x[:,4]<=0).any():
            raise ValueError('Điện trở gas phải dương.')
        x[:,4]=100*np.log(x[:,4])
        return x
    quality=extract(logged(b),logged(e),sid,uid,raw_sha)
    signals=(b.T,e.T)
    signal_id=sha([np.asarray(v,dtype='<f8').tobytes().hex() for v in signals])
    return Trial(quality,signals,boot,start,end,signal_id)


def load(folder):
    folder=Path(folder)
    m=read_json(folder/'metadata.json')
    if (m['schema']!='robonose.dataset.v1' or m['mode']!='HARDWARE' or
            m['status']!='COMPLETE' or m.get('export_finalized') is not True):
        raise ValueError(f'{folder} cần là lượt HARDWARE v1 đã hoàn tất và xuất xong.')
    blob=(folder/'raw.csv').read_bytes()
    rows=list(csv.DictReader(blob.decode('utf-8-sig').splitlines(),strict=True))
    if (not rows or len(rows)!=m['rows'] or len({r['boot_id'] for r in rows})!=1 or
            any(r['trial_id']!=m['trial_id'] or r['session_id']!=m['session_id']
                or r['mode']!='HARDWARE' for r in rows)):
        raise ValueError(f'{folder} có ID hoặc số dòng không khớp.')
    start,end=float(m['started_mono_s']),float(m['finished_mono_s'])
    def phase(name,n):
        group=[r for r in rows if r['phase']==name]
        times=np.array([float(r['mono_s']) for r in group])
        if (len(group)!=n or not np.isfinite(times).all() or np.any(abs(np.diff(times)-1)>.101)
                or times[0]<start or times[-1]>end):
            raise ValueError(f'{folder} sai thời gian hoặc thiếu điểm ở {name}.')
        for r in group:
            if (r['air_path_commanded']!='SAMPLE' or float(r['pump_pwm_pct'])!=80 or
                    r['profile_id']!=CONFIG['profile'] or
                    not all(validity(r,k,s,True) is True for k,s in KEYS) or
                    any(abs(int(r[s+'_adc_count']))>=32767 for _,s in KEYS[:4])):
                raise ValueError(f'{folder} có điểm không hợp lệ hoặc sai cấu hình ở {name}, seq {r.get("seq")}.')
        a=np.array([[float(r[k]) for k,_ in KEYS] for r in group])
        a[:,:4]*=1000
        return a,times
    b,bt=phase('BASELINE',60)
    e,et=phase('EXPOSURE',120)
    if bt[-1]>=et[0]:
        raise ValueError('Thứ tự pha không hợp lệ.')
    return from_arrays(b,e,m['session_id'],m['trial_id'],sha(blob),rows[0]['boot_id'],start,end)


def quality_info(t):
    return dict(trial_id=t.quality.uid,Q=round(t.quality.quality,3),
                weak=bool(t.quality.quality<THRESHOLD),
                channel_Q=t.quality.channels.round(3).tolist())


def enroll(banks,cal):
    labels=list(banks)
    if len(labels)!=3 or any(not k.strip() or not banks[k] for k in labels):
        raise ValueError('Cần đúng ba người, mỗi người ít nhất một mẫu đăng ký.')
    pool=[t for group in banks.values() for t in group]
    if len({(t.quality.session,t.boot) for t in pool})!=1:
        raise ValueError('Khác phiên hoặc lần khởi động thiết bị.')
    if any(len({getattr(t.quality,k) for t in pool})!=len(pool) for k in ('uid','sha')) or len({t.signal_id for t in pool})!=len(pool):
        raise ValueError('Trùng mẫu đăng ký.')
    selected,similarity=separate([[t.quality for t in banks[k]] for k in labels])
    by_id={t.quality.uid:t for t in pool}
    refs=[by_id[v.uid] for v in selected]
    model=PairwiseAdaptiveMatcher(cal,mode='only_time')
    model.enroll([dict(person=label,sid=t.quality.session,id=t.quality.uid,sha=t.quality.sha,
                       signals=t.signals) for label,t in zip(labels,refs)])
    # Persist only the encoded references and enrollment guards, not raw measurements.
    body=clean(dict(version=1,segments=cal['windows'],calibration=sha(cal),
                    session=pool[0].quality.session,boot=pool[0].boot,cutoff=max(t.end for t in pool),
                    ids=[t.quality.uid for t in pool],raw_hashes=[t.quality.sha for t in pool],
                    signals_used=[t.signal_id for t in pool],selected={k:quality_info(t) for k,t in zip(labels,refs)},
                    max_similarity=similarity,state=model.state))
    return dict(body=body,checksum=sha(body))


def restore(record,cal):
    b=record['body']
    if record['checksum']!=sha(b) or b['version']!=1:
        raise ValueError('Tệp phiên không toàn vẹn hoặc không tương thích.')
    if b['segments']!=cal['windows'] or b['calibration']!=sha(cal):
        raise ValueError('Đã đổi SO_DOAN hoặc tham số. Đăng ký lại vào tệp phiên mới hoặc phục hồi cấu hình cũ.')
    model=PairwiseAdaptiveMatcher(cal,mode='only_time')
    state=dict(b['state'])
    state['p']=np.asarray(state['p'],float)
    state['tables']=[{k:np.asarray(v,float) for k,v in t.items()} for t in state['tables']]
    model.state=state
    return model


def predict(record,cal,query):
    model=restore(record,cal)
    b=record['body']
    q=query.quality
    if q.session!=b['session'] or query.boot!=b['boot']:
        raise ValueError('Mẫu thử khác phiên hoặc khác lần khởi động.')
    if q.uid in b['ids'] or q.sha in b['raw_hashes'] or query.signal_id in b['signals_used']:
        raise ValueError('Lượt này đã tham gia đăng ký, kể cả ứng viên L2 không chọn.')
    if query.start<=b['cutoff']:
        raise ValueError('Phải đo mẫu thử sau khi toàn bộ lượt đăng ký kết thúc.')
    r=model.predict(query.signals)
    if r['pred'] is None:
        raise ValueError('Không đủ thông tin chung giữa các mẫu.')
    names=[x['person'] for x in model.state['refs']]
    pairs=[dict(left=names[i],right=names[j],margin=round(float(p['margin']),6))
           for (i,j),p in zip(PAIRS,r['parts'])]
    return clean(dict(**quality_info(query),winner=r['pred'],votes=dict(zip(names,r['votes'])),
                      rule=r['rule'],pairs=pairs,weak_refs=[k for k,v in b['selected'].items() if v['weak']]))
