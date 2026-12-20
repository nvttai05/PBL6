import json
import numpy as np
from .config import CONFIG, GROUPS, pairs_for, sha, read, save
from .calibration import transform

EPS=1e-12


def normalize(u,groups):
    w=np.zeros_like(u,dtype=float)
    for g in groups:
        total=u[g].sum()
        if total>0:
            w[g]=u[g]/total
    return w/w.sum() if w.sum()>0 else w


def weights(s,r,groups,mode='J3'):
    valid=np.isfinite(s)
    g=s/(s+.5)
    u=(.5 if mode=='no_repeat' else r)*(.2+.8*g)
    if mode=='uniform':
        u=np.ones_like(s)
    if mode=='no_adapt':
        u=r.copy()
    u[~valid]=0
    return dict(s=s,g=g,u=u,w=normalize(u,groups))


def distances(x,a,b,w,groups,l2=False):
    mask=np.isfinite(x)&np.isfinite(a)&np.isfinite(b)&(w>0)
    if not mask.any():
        raise ValueError('no common evidence')
    v=normalize(np.where(mask,w,0.),groups)
    power=2 if l2 else 1
    da=abs(x[mask]-a[mask])**power
    db=abs(x[mask]-b[mask])**power
    d1=(v[mask]@da)**(1/power)
    d2=(v[mask]@db)**(1/power)
    c=np.zeros_like(v)
    c[mask]=v[mask]*(db-da)
    return dict(d=[d1,d2],margin=(d2-d1)/(d1+d2+EPS),w=v,c=c,
                mass=w[mask].sum(),count=int(mask.sum()),mask=mask)


def decide(margins,global_d,hashes):
    n=len(hashes)
    if n<2 or len(margins)!=n*(n-1)//2:
        raise ValueError('Incomplete pairwise vote')
    votes=np.zeros(n)
    scores=np.zeros(n)
    for (a,b),m in zip(pairs_for(n),margins):
        scores[a]+=m
        scores[b]-=m
        if abs(m)<=EPS:
            votes[[a,b]]+=.5
        else:
            votes[a if m>0 else b]+=1
    candidates=np.flatnonzero(votes==votes.max())
    method='votes'
    if len(candidates)>1:
        method='margin'
        candidates=candidates[scores[candidates]>=scores[candidates].max()-EPS]
    if len(candidates)>1 and global_d is not None:
        method='global'
        d=np.array(global_d)[candidates]
        candidates=candidates[d<=d.min()+EPS]
    if len(candidates)>1:
        method='hash'
    return int(min(candidates,key=lambda i:hashes[i])),votes,scores,method


class PairwiseAdaptiveMatcher:
    def __init__(self,calibration,config=CONFIG,mode='J3'):
        if sha(config)!=calibration['config']:
            raise ValueError('config mismatch')
        self.cal=calibration
        self.cal_hash=sha(calibration)
        self.mode=mode
        cols=self.cal['columns']
        self.groups=[np.array([c['group']==g for c in cols]) for g in GROUPS]
        self.allowed=np.ones(len(cols),bool)
        for i,c in enumerate(cols):
            if (mode=='only_'+c['group'] or not mode.startswith('only_')) and mode!='drop_'+c['group']:
                continue
            self.allowed[i]=False
        if mode.startswith('sensor_'):
            self.allowed &= np.array([int(mode[-1]) not in c['ids'] for c in cols])
        if mode=='audit_scale':  # Post-hoc sensitivity only, never used in J3.
            self.allowed &= np.asarray(self.cal['scale'],float)>1e-9
        self.state=None

    def enroll(self,refs):
        self.state=None
        n=len(refs)
        if n<2 or len({r['sid'] for r in refs})!=1 or any(
                len({r[k] for r in refs})!=n for k in ['person','id','sha']):
            raise ValueError('Require at least two distinct references in one session')
        hashes=[sha([np.asarray(v,dtype='<f8').tobytes().hex() for v in t['signals'][:2]]) for t in refs]
        if len(set(hashes))!=n:
            raise ValueError('identical signal')
        p=np.stack([transform(t['signals'],self.cal)[1] for t in refs])
        p[:,~self.allowed]=np.nan
        r=np.array(self.cal['r'])
        sep=[abs(p[a]-p[b]) for a,b in pairs_for(n)]
        tables=[weights(s,r,self.groups,self.mode) for s in sep+[np.min(sep,axis=0)]]
        self.state=dict(p=p,valid=np.isfinite(p),tables=tables,hashes=hashes,
                        refs=[{k:t[k] for k in ('sid','person','id','sha')} for t in refs],
                        calibration=self.cal_hash,mode=self.mode)
        return self

    def fingerprint(self):
        return sha(self.state)

    def save(self,path):
        save(path,dict(state=self.state,hash=self.fingerprint(),cal=self.cal))

    @classmethod
    def load(cls,path,expected_calibration):
        data=read(path)
        s=data['state']
        if (sha(s)!=data['hash'] or sha(expected_calibration)!=s['calibration']
                or sha(data['cal'])!=s['calibration']):
            raise ValueError('artifact mismatch')
        model=cls(data['cal'],mode=s['mode'])
        s['p']=np.array(s['p'],float)
        for table in s['tables']:
            for k in table:
                table[k]=np.array(table[k],float)
        model.state=s
        return model

    def predict(self,signals):
        return self.score(transform(signals,self.cal)[1])

    def score(self,x):
        s=self.state
        if s is None:
            raise ValueError('model not enrolled')
        p=s['p']
        glob=s['tables'][-1]['w']
        l2=self.mode=='euclidean'
        parts=[]
        for i,(a,b) in enumerate(pairs_for(len(p))):
            w=glob if self.mode=='global' else s['tables'][i]['w']
            try:
                item=distances(x,p[a],p[b],w,self.groups,l2)
            except ValueError:
                return dict(pred=None,error='no common evidence',pair=i)
            c=item['c']
            item['groups']=[c[g].sum() for g in self.groups]
            channels=np.zeros(self.cal['n'])
            for j in np.flatnonzero(c):
                ids=self.cal['columns'][j]['ids']
                for k in ids:
                    channels[k]+=c[j]/len(ids)
            item['channels']=channels
            parts.append(item)
        wg=normalize(np.where(np.isfinite(x),glob,0.),self.groups)
        mask=wg>0
        gd=None
        if mask.any():
            power=2 if l2 else 1
            gd=((abs(p[:,mask]-x[mask])**power)@wg[mask])**(1/power)
        winner,votes,scores,rule=decide([i['margin'] for i in parts],gd,s['hashes'])
        return dict(pred=s['refs'][winner]['person'],parts=parts,votes=votes,scores=scores,
                    rule=rule,global_d=gd,valid=np.isfinite(x))
