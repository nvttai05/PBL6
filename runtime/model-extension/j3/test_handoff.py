"""Offline regression checks, no sensor, raw data, network or serial port needed."""
import json
import unittest
from dataclasses import replace
import numpy as np
from run import demo
from j3.session import calibration, enroll, predict, from_arrays, settings
from j3.calibration import boundaries


def trial(i,session='demo'):
    rng=np.random.default_rng(i)
    b=1000+rng.normal(size=(60,5))
    e=1000+rng.normal(size=(120,5))+rng.normal(size=5)*10
    return from_arrays(b,e,session,str(i),str(i),'boot',i*400,i*400+300)


class Checks(unittest.TestCase):
    def setUp(self):
        self.cal=calibration(settings())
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
            enroll({'A':[trial(1)],'B':[trial(2)]},self.cal)

    def test_session_guards(self):
        for q in (trial(1),trial(2),trial(5,'other'),replace(trial(5),boot='other'),trial(0)):
            with self.assertRaises(ValueError):
                predict(self.state,self.cal,q)

    def test_change_model(self):
        with self.assertRaises(ValueError):
            predict(self.state,calibration(6 if settings()!=6 else 55),trial(5))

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
