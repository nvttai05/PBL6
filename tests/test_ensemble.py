import copy
import math
import pytest

from robonose_s3.ensemble import MEMBERS, POLICY, fuse, ranks


def profile(method, **extra):
    return dict(method=method, version='test.v1', tie_policy=POLICY,
                weights={m: 1/3 for m in MEMBERS}, **extra)


def example():
    return {'v3': {'A': .8, 'B': .7, 'C': .2},
            'v4': {'A': .6, 'B': .9, 'C': .3},
            'features36': {'A': -6., 'B': -2., 'C': -10.}}


@pytest.mark.parametrize('method', ['vote','rrf','borda','gallery_minmax','fixed_zscore'])
def test_example_and_permutation(method):
    p=profile(method, k=60, calibration={m:{'mean':0,'std':1} for m in MEMBERS})
    result=fuse(example(),p)
    assert result['winner_id']=='B'
    assert result==fuse({m:dict(reversed(list(v.items()))) for m,v in example().items()},p)
    row=next(r for r in result['ranking'] if r['candidate_id']=='B')
    assert row['fusion_score']==pytest.approx(sum(row['contributions'].values()))
    if method=='vote': assert row['votes']==2
    if method=='rrf': assert row['score']==pytest.approx((2/61+1/62)/3)
    if method=='gallery_minmax': assert row['score']==pytest.approx(17/18)


def test_vote_abstentions_and_no_fallback():
    x={m:{'A':0.,'B':0.,'C':0.} for m in MEMBERS}
    x['v3']['A']=1; x['v4']['A']=1
    assert fuse(x,profile('vote'))['winner_id']=='A'
    x['v4']={'A':0,'B':1,'C':0}
    result=fuse(x,profile('vote'))
    assert result['winner_id'] is None and result['status']=='NO_CONSENSUS'
    assert result['abstentions']==['features36']
    x['features36']['C']=1
    assert fuse(x,profile('vote'))['status']=='NO_CONSENSUS'


def test_midrank_anchor_and_constant_minmax():
    assert ranks({'A':3,'B':3,'C':1})=={'A':1.5,'B':1.5,'C':3}
    # Close(A,B), close(B,C), but C must not chain into A's group.
    assert ranks({'A':1,'B':1-1e-6,'C':1-2e-6})['C']==3
    result=fuse({m:{'A':7.,'B':7.+1e-8} for m in MEMBERS},profile('gallery_minmax'))
    assert result['status']=='TIED' and result['winner_id'] is None
    assert all(r['score']==0 for r in result['ranking'])
    assert len(result['warnings'])==3


@pytest.mark.parametrize('method',['vote','rrf','gallery_minmax'])
def test_empty_and_single_gallery(method):
    p=profile(method,k=60)
    assert fuse({m:{} for m in MEMBERS},p)['status']=='UNAVAILABLE'
    result=fuse({m:{'A':1.} for m in MEMBERS},p)
    assert 'INSUFFICIENT_COMPETITION' in result['warnings']


def test_fail_invalid_weights_gallery_scores_and_calibration():
    p=profile('rrf',k=60);p['weights']['v3']=.5
    with pytest.raises(ValueError,match='1/3'): fuse(example(),p)
    x=example();del x['v3']['A']
    with pytest.raises(ValueError,match='same'): fuse(x,profile('rrf',k=60))
    x=example();x['v3']['A']=math.nan
    with pytest.raises(ValueError,match='Nonfinite'): fuse(x,profile('rrf',k=60))
    with pytest.raises(ValueError,match='calibration'): fuse(example(),profile('fixed_zscore'))


def test_gallery_minmax_changes_but_fixed_zscore_pairs_do_not():
    x=example(); y=copy.deepcopy(x)
    for m in MEMBERS:y[m]['D']=-100.
    def scores(result):return {r['candidate_id']:r['score'] for r in result['ranking']}
    p=profile('gallery_minmax')
    assert scores(fuse(x,p))['A']!=scores(fuse(y,p))['A']
    p=profile('fixed_zscore',calibration={m:{'mean':0,'std':2} for m in MEMBERS})
    assert scores(fuse(x,p))['A']==scores(fuse(y,p))['A']
