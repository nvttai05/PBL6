"""List eligibility, pagination and profile removal using isolated DBs only."""
import hashlib
import threading
import uuid
from sqlalchemy import select, func

from conftest import signup, login
from test_workflows import fast, ready, person, start, done, until, inference
from product.backend.models import Measurement, OdorSample, Person, InferenceResult, SystemLog
from product.backend.services.ai import MockAI


def seed_list(db, owner, count=125, person_id=None):
    ids=[]
    for i in range(count):
        m=Measurement(owner_id=owner,purpose='IDENTIFICATION',status='COMPLETED',config={},idempotency_key=str(uuid.uuid4()))
        db.add(m);db.flush()
        s=OdorSample(measurement_id=m.id,owner_id=owner,display_name=f'Scent-{i:03}',mode='SIMULATED',
            reference_person_id=person_id,reference_status=('QUERY','REGISTERED','REVOKED')[i%3],
            process_status='COMPLETE',finalized=True,raw_sha256=f'{i:064x}',folder='list-fixture',qc={})
        db.add(s);db.flush();ids.append(s.id)
    db.commit();return ids


def test_all_eligible_statuses_full_search_pagination_and_scope(client):
    owner=signup(client)['id'];client.headers.update(login(client))
    with client.app.state.sessions() as db:
        ids=seed_list(db,owner)
        # Rows disallowed for selection are filtered BEFORE paging/counting.
        db.get(OdorSample,ids[0]).process_status='ABORTED'
        db.get(OdorSample,ids[1]).finalized=False
        db.get(OdorSample,ids[2]).mode='HARDWARE';db.commit()
    def listing(extra=''):return client.get('/api/v1/samples?eligible_for_inference=true&paged=true&limit=20'+extra).json()
    page=listing();assert page['total']==122 and len(page['items'])==20 and page['has_more']
    assert {r['reference_status'] for r in page['items']}=={'QUERY','REGISTERED','REVOKED'}
    all_ids=[]
    for offset in range(0,122,20):all_ids += [r['id'] for r in listing('&offset='+str(offset))['items']]
    assert len(set(all_ids))==122 and not set(ids[:3]).intersection(all_ids)
    found=listing('&q=Scent-003');assert found['total']==1 and found['items'][0]['id']==ids[3]
    combined=listing('&q=Scent-12&status=REGISTERED');assert all(r['reference_status']=='REGISTERED' for r in combined['items'])
    assert client.get('/api/v1/samples/'+ids[3]+'/eligibility').status_code==200
    assert client.get('/api/v1/samples/'+ids[2]+'/eligibility').status_code==409
    assert client.post('/api/v1/samples/'+ids[2]+'/inferences',json={'task':'IDENTIFICATION','idempotency_key':str(uuid.uuid4())}).status_code==409
    signup(client,'otheruser');client.headers.update(login(client,'otheruser'))
    assert listing()['total']==0
    assert client.get('/api/v1/samples/'+ids[3]+'/eligibility').status_code==404
    assert isinstance(client.get('/api/v1/samples').json(),list)


def test_delete_profile_keeps_raw_history_and_sample_can_be_query(ready,fast):
    p=person(ready);m=done(ready,start(ready,'ENROLLMENT',p['id']))
    until(lambda:(j if (j:=ready.get('/api/v1/measurements/'+m['id']).json().get('workflow_job')) and j['status']=='SUCCEEDED' else None))
    with ready.app.state.sessions() as db:
        s=db.get(OdorSample,m['sample_id']);raw=fast.data_root/s.folder/'raw.csv';before=raw.read_bytes()
        jobs=db.scalar(select(func.count()).select_from(InferenceResult).where(InferenceResult.sample_id==s.id))
    assert ready.request('DELETE','/api/v1/persons/'+p['id'],json={}).status_code==200
    assert ready.request('DELETE','/api/v1/persons/'+p['id'],json={}).status_code==200
    assert all(x['id']!=p['id'] for x in ready.get('/api/v1/persons').json())
    assert ready.get('/api/v1/dashboard').json()['persons']==0
    assert ready.patch('/api/v1/persons/'+p['id'],json={'display_name':'Attempt restore','consent':True}).status_code==409
    assert ready.post('/api/v1/persons/'+p['id']+'/reference',json={'sample_id':m['sample_id']}).status_code==409
    s=ready.get('/api/v1/samples/'+m['sample_id']).json()
    assert s['reference_status']=='REVOKED' and s['reference_person_id']==p['id'] and s['eligible_for_inference']
    assert ready.get('/api/v1/samples/'+s['id']+'/eligibility').status_code==200
    assert raw.read_bytes()==before and hashlib.sha256(before).hexdigest()==s['raw_sha256']
    with ready.app.state.sessions() as db:
        assert db.get(Person,p['id']).status=='DELETED'
        assert db.get(Measurement,m['id']).person_id==p['id']
        assert db.scalar(select(func.count()).select_from(InferenceResult).where(InferenceResult.sample_id==s['id']))==jobs
        assert db.scalar(select(func.count()).select_from(SystemLog).where(SystemLog.action=='PERSON_DELETED'))==1
    assert inference(ready,s['id'],'IDENTIFICATION')['status']=='NO_REFERENCE'


def test_delete_blocks_active_enrollment_and_other_owner(ready):
    p=person(ready)
    with ready.app.state.sessions() as db:
        owner=db.get(Person,p['id']).owner_id
        m=Measurement(owner_id=owner,person_id=p['id'],purpose='ENROLLMENT',status='FINALIZING',config={},idempotency_key=str(uuid.uuid4()))
        db.add(m);db.commit();mid=m.id
    assert ready.request('DELETE','/api/v1/persons/'+p['id'],json={}).status_code==409
    with ready.app.state.sessions() as db:assert db.get(Person,p['id']).status=='ACTIVE'
    signup(ready,'outsider');ready.headers.update(login(ready,'outsider'))
    assert ready.request('DELETE','/api/v1/persons/'+p['id'],json={}).status_code==404
    with ready.app.state.sessions() as db:db.get(Measurement,mid).status='FAILED';db.commit()


def test_deleted_reference_cannot_commit_inflight_identity_result(ready):
    p=person(ready);done(ready,start(ready,'ENROLLMENT',p['id']))
    q=done(ready,start(ready))
    until(lambda:(j if (j:=ready.get('/api/v1/measurements/'+q['id']).json().get('workflow_job')) and j['status']=='SUCCEEDED' else None))
    entered=threading.Event();release=threading.Event()
    class Blocking(MockAI):
        def identify(self,query_sample,references):
            entered.set();assert release.wait(5)
            return super().identify(query_sample,references)
    ready.app.state.ai.adapter=Blocking()
    try:
        r=ready.post('/api/v1/samples/'+q['sample_id']+'/inferences',json={'task':'IDENTIFICATION','idempotency_key':str(uuid.uuid4())})
        assert r.status_code==202 and entered.wait(3)
        assert ready.request('DELETE','/api/v1/persons/'+p['id'],json={}).status_code==200
        release.set()
        row=until(lambda:(j if (j:=ready.get('/api/v1/inferences/'+r.json()['id']).json())['status'] not in ('PENDING','RUNNING') else None))
        assert row['status']=='UNAVAILABLE' and 'REVOKED' in row['payload']['reason']
    finally:release.set()


def test_people_history_lists_count_filter_before_page(client):
    owner=signup(client)['id'];client.headers.update(login(client))
    with client.app.state.sessions() as db:
        for i in range(27):db.add(Person(owner_id=owner,display_name=f'Person {i:02}',code=str(i),consent=True,status='DELETED' if i==0 else 'ACTIVE'))
        seed_list(db,owner,25)
    p=client.get('/api/v1/persons?paged=true&limit=20').json();assert p['total']==26 and len(p['items'])==20
    assert client.get('/api/v1/persons?paged=true&q=Person%2000').json()['total']==0
    assert client.get('/api/v1/measurements?paged=true&status=COMPLETED&limit=20').json()['total']==25
    assert client.get('/api/v1/samples?paged=true&limit=0').status_code==422


def test_delete_requires_csrf_and_admin_can_remove_other_owner(client):
    from product.backend.models import User
    owner=signup(client)['id'];client.headers.update(login(client))
    p=person(client)
    token=client.headers.pop('x-csrf-token')
    assert client.request('DELETE','/api/v1/persons/'+p['id'],json={}).status_code==403
    client.headers['X-CSRF-Token']=token
    admin=signup(client,'admincandidate')['id']
    with client.app.state.sessions() as db:db.get(User,admin).role='ADMIN';db.commit()
    client.headers.update(login(client,'admincandidate'))
    assert client.request('DELETE','/api/v1/persons/'+p['id'],json={}).status_code==200
    with client.app.state.sessions() as db:assert db.get(Person,p['id']).owner_id==owner
    rows=client.get('/api/v1/admin/users?paged=true&q=sampleuser&limit=20').json()
    assert rows['total']==1 and rows['items'][0]['id']==owner
    assert 'password_hash' not in rows['items'][0]
    logs=client.get('/api/v1/admin/logs?paged=true&q=PERSON_DELETED').json()
    assert logs['total']==1 and logs['items'][0]['action']=='PERSON_DELETED'
