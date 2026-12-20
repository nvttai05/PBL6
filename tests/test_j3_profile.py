import json
from types import SimpleNamespace

import pytest

from product.backend.database import make_engine, migrate, sessions
from product.backend.models import Measurement, OdorSample, Person, Setting, User
from product.backend.services import j3_profile


def test_owner_profile_keeps_several_candidates_and_rejects_revocation(tmp_path):
    db_path=tmp_path/'db.sqlite3'
    migrate(db_path)
    engine=make_engine(db_path)
    try:
        with sessions(engine)() as db:
            db.add(User(id='owner',username='owner',display_name='Owner',password_hash='test'))
            db.add(User(id='other',username='other',display_name='Other',password_hash='test'))
            db.commit()
            for i in range(3):
                db.add(Person(id=f'p{i}',owner_id='owner',display_name=f'Person {i}',code=f'code-{i}',consent=True))
            db.commit()
            for i in range(3):
                for n in range(2):
                    suffix=f'{i}-{n}'
                    m=Measurement(id=f'm{suffix}',owner_id='owner',person_id=f'p{i}',session_id=None,
                                  purpose='ENROLLMENT',status='COMPLETED',idempotency_key=f'key-{suffix}',
                                  config={'j3_candidate':True})
                    db.add(m);db.flush()
                    s=OdorSample(id=f's{suffix}',owner_id='owner',measurement_id=m.id,display_name=suffix,
                                 mode='HARDWARE',folder=suffix,raw_sha256=suffix,process_status='COMPLETE',
                                 finalized=True,reference_status='QUERY')
                    db.add(s)
            db.commit()
            groups=j3_profile.candidates(db,'owner',None,j3_profile.people(db,'owner'))
            assert all(len(group)==2 for group in groups.values())
            assert j3_profile.candidates(db,'other',None,j3_profile.people(db,'other'))=={}
            entry={'id':'s0-0','sha':'0-0','person':'p0'}
            profile={'id':'profile','device_session':None,'people':['p0','p1','p2'],'entries':[entry]}
            db.add(Setting(key=j3_profile.profile_key('owner'),value=json.dumps(profile)))
            db.commit()
            assert j3_profile.check(db,'owner','profile')['id']=='profile'
            with pytest.raises(ValueError):
                j3_profile.check(db,'other','profile')
            db.get(OdorSample,'s0-0').reference_status='REVOKED'
            db.commit()
            with pytest.raises(ValueError,match='thu hồi'):
                j3_profile.check(db,'owner','profile')
    finally:
        engine.dispose()


def test_approval_requires_exact_cohort_before_starting_worker(monkeypatch):
    monkeypatch.setattr(j3_profile,'people',lambda *args: [SimpleNamespace(id='p')])
    monkeypatch.setattr(j3_profile,'candidates',lambda *args: {'p': []})
    with pytest.raises(ValueError,match='đúng ba'):
        j3_profile.enrollment(None,None,'owner','session',{'p':['sample']})
