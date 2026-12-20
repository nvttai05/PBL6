SO_DOAN = 55  # Chỉ đổi số này. Dùng số nguyên từ 6 đến 120.

import argparse
import csv
import json
from pathlib import Path
import sys
import numpy as np
from j3.session import (calibration, load, enroll, predict, read_json, quality_info, from_arrays)


def demo(cal,people=3):
    """Small synthetic in-memory fixture, separate from hardware input."""
    if people<2:
        raise ValueError('Demo cần ít nhất 2 người.')
    rng=np.random.default_rng(55)
    labels=[chr(65+i) if i<26 else f'P{i+1}' for i in range(people)]
    shifts=[[40,-10,12,-35,1800],[-32,12,-18,41,-1700],[8,30,33,15,3100]]
    extra=np.random.default_rng(2026)
    for _ in range(3,people):
        shifts.append(extra.uniform(-1,1,5)*[45,45,45,45,3500])
    def make(i,j):
        center=np.array([1100.,650.,890.,1650.,100000.])
        noise=np.array([.35,.4,.4,.5,80.])
        b=center+rng.normal(size=(60,5))*noise
        shape=(1-np.exp(-np.arange(1,121)[:,None]/25))
        shift=np.asarray(shifts[i])
        e=center+shape*shift*(1+j/30)+rng.normal(size=(120,5))*noise
        key=f'sim-{i}-{j}'
        start=400*(i+people*j)
        return from_arrays(b,e,'SIMULATED',key,key,'SIM',start,start+300)
    banks={k:[make(i,0),make(i,1)] for i,k in enumerate(labels)}
    record=enroll(banks,cal)
    out=[predict(record,cal,make(i,2)) for i in range(people)]
    return dict(mode='SIMULATED',person_count=people,expected=labels,
                correct=sum(r['winner']==k for r,k in zip(out,labels)),
                selection=record['body']['selection'],queries=out)


def main():
    ap=argparse.ArgumentParser(description='RoboNose J3 • nhận diện trong cùng phiên')
    sub=ap.add_subparsers(dest='action',required=True)
    sim=sub.add_parser('demo',help='Chạy thử bằng dữ liệu mô phỏng')
    sim.add_argument('--people',type=int,default=3,help='Số người mô phỏng, tối thiểu 2')
    sub.add_parser('verify',help='Kiểm tra J3 và mọi cách chia đoạn')
    check=sub.add_parser('check',help='Kiểm tra tín hiệu từng lượt')
    check.add_argument('folders',type=Path,nargs='+')
    reg=sub.add_parser('enroll',help='Chọn và khóa một chuẩn mỗi người')
    reg.add_argument('--ref',action='append',nargs=2,metavar=('TEN','THU_MUC'),required=True,
                     help='Ít nhất 2 tên khác nhau. Lặp tên để thêm mẫu cho cùng người.')
    reg.add_argument('--save',type=Path,required=True)
    test=sub.add_parser('predict',help='Nhận diện một hay nhiều lượt mới')
    test.add_argument('--session',type=Path,required=True)
    test.add_argument('--query',action='append',type=Path,required=True)
    args=ap.parse_args()
    n=SO_DOAN
    cal=calibration(n)
    out=dict(segments=n,features=5*n)
    if args.action=='demo':
        out.update(demo(cal,args.people))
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
        out.update(saved=str(args.save),person_count=len(banks),selection=state['body']['selection'],
                   selected=state['body']['selected'],
                   max_similarity=state['body']['max_similarity'])
    else:
        state=read_json(args.session)
        out['person_count']=len(state['body']['selected'])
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
