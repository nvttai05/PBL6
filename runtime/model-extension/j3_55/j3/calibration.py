"""Fixed non-overlapping windows for one J3 only_time variant."""
import numpy as np
from .features import response


def boundaries(count):
    if not 1 <= count <= 120:
        raise ValueError("Expected 1 to 120 nonempty windows")
    return np.rint(np.linspace(0,120,count+1)).astype(int)


def medians(signals, count):
    cuts=boundaries(count)
    y=response(signals,5)['y']
    if 120 % count:
        return np.stack([np.median(y[:,a:b],axis=1) for a,b in zip(cuts,cuts[1:])],axis=1).ravel()
    return np.median(y.reshape(5,count,120//count),axis=2).ravel()


def transform(signals,cal):
    f=medians(signals,cal['windows'])
    return f,(f-np.asarray(cal['center'],float))/np.asarray(cal['scale'],float)
