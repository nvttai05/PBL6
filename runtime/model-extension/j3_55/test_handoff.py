"""Offline regression checks, no sensor, raw data, network or serial port needed."""
import json
import unittest
from dataclasses import replace
import numpy as np
from run import demo, SO_DOAN
from j3.session import calibration, enroll, predict, from_arrays
from j3.calibration import boundaries
from j3.pairwise_model import decide
from j3.config import sha


def trial(i,session='demo'):
    rng=np.random.default_rng(i)
    b=1000+rng.normal(size=(60,5))
    e=1000+rng.normal(size=(120,5))+rng.normal(size=5)*10
    return from_arrays(b,e,session,str(i),str(i),'boot',i*400,i*400+300)


class Checks(unittest.TestCase):
    def setUp(self):
        self.cal=calibration(SO_DOAN)
        self.banks={'A':[trial(1),trial(2)],'B':[trial(3)],'C':[trial(4)]}
        self.state=enroll(self.banks,self.cal)

    def test_parameters(self):
        for count in range(6,121):
            cal=calibration(count)
            self.assertEqual(len(cal['r']),5*count)
            limits=boundaries(count)
            self.assertTrue(all(np.diff(limits)>0))
            self.assertEqual(list(limits[[0,-1]]),[0,120])
            self.assertEqual([c['window'] for c in cal['columns'][:count]],
                             [list(pair) for pair in zip(limits,limits[1:])])

    def test_invalid_count(self):
        for n in (5,121,6.5,True,'55'):
            with self.assertRaises(ValueError):
                calibration(n)

    def test_synthetic(self):
        for n in (6,55,120):
            self.assertEqual([q['winner'] for q in demo(calibration(n))['queries']],list('ABC'))

    def test_distinct_references(self):
        with self.assertRaises(ValueError):
            enroll({'A':[trial(1)],'B':[trial(1)],'C':[trial(4)]},self.cal)
        with self.assertRaises(ValueError):
            enroll({'A':[trial(1),trial(2)]},self.cal)
        for label in ('','  ',' A '):
            with self.assertRaises(ValueError):
                enroll({'A':[trial(1)],label:[trial(2)]},self.cal)

    def test_group_sizes(self):
        for n in (2,3,4,5,6):
            result=demo(self.cal,n)
            self.assertEqual(result['correct'],n)
            for q in result['queries']:
                pairs={(p['left'],p['right']) for p in q['pairs']}
                self.assertEqual(len(pairs),n*(n-1)//2)
                self.assertEqual(len(q['votes']),n)
                self.assertEqual(sum(q['votes'].values()),len(pairs))
                self.assertLessEqual(max(q['votes'].values()),n-1)

    def test_large_search(self):
        banks={f'P{i}':[trial(1+3*i+j) for j in range(3)] for i in range(10)}
        for bank in banks.values():
            for t in bank:
                t.quality=replace(t.quality,channels=np.full(5,3.))
        state=enroll(banks,self.cal)
        self.assertEqual(state['body']['selection'],dict(method='coordinate',combinations=59049))
        self.assertEqual(len(state['body']['selected']),10)
        out=predict(state,self.cal,trial(31))
        self.assertEqual(len(out['pairs']),45)
        reverse=enroll(dict(reversed(list(banks.items()))),self.cal)
        self.assertEqual(reverse['body']['selected'],state['body']['selected'])
        self.assertEqual(predict(reverse,self.cal,trial(31))['winner'],out['winner'])

    def test_old_session_and_missing_pair(self):
        old=json.loads(json.dumps(self.state))
        del old['body']['selection']
        old['checksum']=sha(old['body'])
        self.assertEqual(predict(old,self.cal,trial(5)),predict(self.state,self.cal,trial(5)))
        old['body']['state']['tables'].pop()
        old['checksum']=sha(old['body'])
        with self.assertRaises(ValueError):
            predict(old,self.cal,trial(5))

    def test_ties(self):
        winner,votes,_,rule=decide([0],[2,1],['a','b'])
        self.assertEqual((winner,list(votes),rule),(1,[.5,.5],'global'))
        self.assertEqual(decide([0]*6,None,['c','d','b','a'])[0],3)
        with self.assertRaises(ValueError):
            decide([0]*3,None,['c','d','b','a'])

    def test_session_guards(self):
        for q in (trial(1),trial(2),trial(5,'other'),replace(trial(5),boot='other'),trial(0)):
            with self.assertRaises(ValueError):
                predict(self.state,self.cal,q)

    def test_change_model(self):
        with self.assertRaises(ValueError):
            predict(self.state,calibration(6 if SO_DOAN!=6 else 55),trial(5))

    def test_state_immutable(self):
        stored=json.dumps(self.state)
        r=predict(json.loads(stored),self.cal,trial(5))
        self.assertEqual(predict(self.state,self.cal,trial(5)),r)
        self.assertEqual(json.dumps(self.state),stored)
        broken=json.loads(stored)
        broken['body']['cutoff']=0
        with self.assertRaises(ValueError):
            predict(broken,self.cal,trial(5))


if __name__=='__main__':
    unittest.main(verbosity=2)
