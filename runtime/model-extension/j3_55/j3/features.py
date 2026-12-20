import numpy as np


def slope(x):
    w=np.arange(x.shape[-1])-(x.shape[-1]-1)/2
    return x@w/(w@w)


def response(signals,n=5):
    b,e=[np.array(a[:n],dtype=float,copy=True) for a in signals]
    if b.shape!=(n,60) or e.shape!=(n,120):
        raise ValueError('phase shape')
    ok=np.isfinite(b).all(1)&np.isfinite(e).all(1)
    ok[4] &= (b[4]>0).all() and (e[4]>0).all()
    b[~ok]=np.nan
    e[~ok]=np.nan
    anchor=np.median(b[:,-30:],1)
    y=e-anchor[:,None]
    if ok[4]:
        y[4]=100*np.log(e[4]/anchor[4])
        b[4]=100*np.log(b[4])
    return dict(y=y,blocks=np.median(y.reshape(n,24,5),2),anchor=anchor,
                std=b.std(1,ddof=1),slope=slope(b),late=np.median(y[:,-30:],1))


