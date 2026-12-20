from dataclasses import dataclass
from itertools import product
import numpy as np

FLOOR=np.array([.375,.375,.375,.375,.1])
THRESHOLD=2.0

@dataclass(frozen=True)
class Sample:
    session: str
    uid: str
    sha: str
    channels: np.ndarray
    curves: np.ndarray
    sd: np.ndarray

    @property
    def quality(self):
        return float(np.median(self.channels))


def extract(b,e,session,uid,sha):
    if b.shape!=(60,5) or e.shape!=(120,5) or not np.isfinite(np.vstack((b,e))).all():
        raise ValueError('Expected finite baseline 60x5 and exposure 120x5')
    if np.any(np.ptp(e,axis=0)==0):
        raise ValueError('Flat exposure channel')
    base=np.median(b[-30:],axis=0)
    sd=np.maximum(b.std(axis=0,ddof=1),FLOOR)
    blocks=np.median(e.reshape(12,10,5),axis=1)-base
    strength=np.median(abs(blocks),axis=0)/sd
    return Sample(session,uid,sha,strength,blocks,sd)


def choose(candidates):
    if not candidates or len({v.session for v in candidates})!=1:
        raise ValueError('Need candidates in one session')
    return max(candidates,key=lambda v:v.quality)


def unit(x):
    return x/max(float(np.linalg.norm(x)),1e-10)


def views(v,scale):
    # Static response direction and multichannel trajectory, with compressed peaks.
    x=v.curves/scale
    shape=x-x.mean(axis=0)
    return np.stack([unit(np.arcsinh(a)) for a in (x,shape)])


def separate(banks,threshold=THRESHOLD):
    """L2: choose a single triple from verified enrollment measurements only."""
    pool=[v for bank in banks for v in bank]
    if len(banks)!=3 or any(not b for b in banks) or len({v.session for v in pool})!=1:
        raise ValueError('Require three nonempty groups in one session')
    if len({v.uid for v in pool})!=len(pool) or len({v.sha for v in pool})!=len(pool):
        raise ValueError('Repeated enrollment')
    eligible=[[v for v in b if v.quality>=threshold] or [choose(b)] for b in banks]
    scale=np.median([v.sd for v in pool],axis=0)
    encoded={v.uid:views(v,scale).reshape(-1) for v in pool}
    def cost(refs):
        x=np.stack([encoded[v.uid] for v in refs])
        pairs=(x@x.T/2)[np.triu_indices(3,1)]
        return float(pairs.max()),float(pairs.mean()),sorted(v.sha for v in refs)
    refs=min(product(*eligible),key=cost)
    return refs,cost(refs)[0]


