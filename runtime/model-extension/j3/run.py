"""RoboNose J3 + L2. Offline CLI for completed S3 exports."""
import argparse
import csv
import json
from pathlib import Path
import sys
import numpy as np
from j3.session import (settings, calibration, load, enroll, predict, read_json, quality_info, from_arrays)


def demo(cal):
    """Small synthetic in-memory fixture, separate from hardware input."""
    rng=np.random.default_rng(55)
    def make(i,j):
        center=np.array([1100.,650.,890.,1650.,100000.])
        noise=np.array([.35,.4,.4,.5,80.])
        b=center+rng.normal(size=(60,5))*noise
        shape=(1-np.exp(-np.arange(1,121)[:,None]/25))
        shift=np.array([[40,-10,12,-35,1800],[-32,12,-18,41,-1700],[8,30,33,15,3100]])[i]
        e=center+shape*shift*(1+j/30)+rng.normal(size=(120,5))*noise
        key=f'sim-{i}-{j}'
        start=400*(i+3*j)
        return from_arrays(b,e,'SIMULATED',key,key,'SIM',start,start+300)
    banks={k:[make(i,0),make(i,1)] for i,k in enumerate('ABC')}
    record=enroll(banks,cal)
    out=[predict(record,cal,make(i,2)) for i in range(3)]
    if [r['winner'] for r in out]!=list('ABC'):
        raise ValueError('Kiểm tra mô phỏng chưa đạt.')
    return dict(mode='SIMULATED',expected=['A','B','C'],queries=out)


def main():
    ap=argparse.ArgumentParser(description='RoboNose J3 • nhận diện trong cùng phiên')
    sub=ap.add_subparsers(dest='action',required=True)
    sub.add_parser('demo',help='Chạy thử A/B/C bằng dữ liệu mô phỏng')
    sub.add_parser('verify',help='Kiểm tra 115 bộ tham số')
    check=sub.add_parser('check',help='Kiểm tra tín hiệu từng lượt')
    check.add_argument('folders',type=Path,nargs='+')
    reg=sub.add_parser('enroll',help='Chọn và khóa một chuẩn mỗi người')
    reg.add_argument('--ref',action='append',nargs=2,metavar=('TEN','THU_MUC'),required=True)
    reg.add_argument('--save',type=Path,required=True)
    test=sub.add_parser('predict',help='Nhận diện một hay nhiều lượt mới')
    test.add_argument('--session',type=Path,required=True)
    test.add_argument('--query',action='append',type=Path,required=True)
    args=ap.parse_args()
    n=settings()
    cal=calibration(n)
    out=dict(segments=n,features=5*n)
    if args.action=='demo':
        out.update(demo(cal))
    elif args.action=='verify':
        for i in range(6,121):
            calibration(i)
        out.update(checked=115,status='OK')
    elif args.action=='check':
        out['samples']=[dict(folder=str(p),**quality_info(load(p))) for p in args.folders]
    elif args.action=='enroll':
        banks={}
        for label,path in args.ref:
            banks.setdefault(label.strip(),[]).append(load(path))
        state=enroll(banks,cal)
        payload=json.dumps(state,ensure_ascii=False,allow_nan=False,indent=2)
        with args.save.open('x',encoding='utf8') as f:
            f.write(payload)
        out.update(saved=str(args.save),selected=state['body']['selected'],
                   max_similarity=state['body']['max_similarity'])
    else:
        state=read_json(args.session)
        out['queries']=[]
        seen=set()
        for p in args.query:
            trial=load(p)
            if trial.signal_id in seen:
                raise ValueError('Trùng mẫu trong danh sách thử.')
            seen.add(trial.signal_id)
            out['queries'].append(dict(folder=str(p),**predict(state,cal,trial)))
    print(json.dumps(out,ensure_ascii=False,allow_nan=False,indent=2))


if __name__=='__main__':
    try:
        main()
    except FileExistsError:
        sys.exit('Tệp phiên đã tồn tại. Chọn --save với tên mới để tránh ghi đè.')
    except (ValueError,KeyError,TypeError,OSError,csv.Error) as e:
        sys.exit('Không chạy được. Kiểm tra cấu hình và dữ liệu. '+str(e))
