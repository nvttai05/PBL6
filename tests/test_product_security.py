from dataclasses import replace
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import stat
import time
import uuid
from contextlib import closing

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select, update

from product.backend.cli import bootstrap_admin
from product.backend.config import Settings
from product.backend.database import migrate
from product.backend.models import AuthSession, InferenceResult, Measurement, OdorSample, User
from product.backend.security import COOKIE, MAX_REQUEST_BYTES

BASE = 'https://robonose.test'
XSS_LABEL = '<b data-robonose-marker>Kiểm thử hiển thị</b>'
PRIVATE_TEXT = 'private-test-value-' + secrets.token_hex(8)


class TemporaryCredentials(dict):
    def __repr__(self):
        return '<temporary test credentials>'


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("ROBONOSE_PRODUCT_CONFIG", str(Path("configs/product.pi.example.json").resolve()))
    from product.backend.main import create_app
    settings = replace(Settings(), database_path=tmp_path/'store'/'product.sqlite3',
                       data_root=tmp_path/'raw', backup_root=tmp_path/'backups',
                       log_path=tmp_path/'logs'/'api.log', mode='simulation', hardware_enabled=False,
                       serial_port='', ai_adapter='mock', cookie_secure=True, allowed_origins=(BASE,),
                       api_docs_enabled=False, simulation_speed=10)
    migrate(settings.database_path)
    password = secrets.token_urlsafe(24)
    credentials = TemporaryCredentials({name: {'username': name, 'password': password}
                                        for name in ('alice', 'bobby', 'opsadmin')})
    bootstrap_admin(settings, 'opsadmin', 'Test administrator', password)
    app = create_app(settings)

    @app.get('/api/v1/test-error')
    def sample_failure():
        raise RuntimeError(PRIVATE_TEXT)

    app.router.routes.insert(0, app.router.routes.pop())

    with TestClient(app, base_url=BASE, headers={'Origin': BASE}, raise_server_exceptions=False) as client:
        for name in ('alice', 'bobby'):
            assert client.post('/api/v1/auth/register', json={**credentials[name], 'display_name':name}).status_code == 201
        yield app, client, settings, credentials


def login(client, credentials, name):
    client.cookies.clear()
    response = client.post('/api/v1/auth/login', json=credentials[name])
    assert response.status_code == 200
    return {'X-CSRF-Token': response.json()['csrf_token']}, response


def sample_for_bob(app, settings):
    raw = b'phase,value\nBASELINE,1\n'
    folder = settings.data_root/'simulation'/'fixture'
    folder.mkdir(parents=True)
    (folder/'raw.csv').write_bytes(raw)
    trial = str(uuid.uuid4())
    (folder/'metadata.json').write_text(json.dumps({'trial_id':trial, 'export_finalized':True}))
    with app.state.sessions() as db:
        bob = db.scalar(select(User).where(User.username=='bobby'))
        m = Measurement(owner_id=bob.id, idempotency_key=uuid.uuid4().hex, purpose='COFFEE',
                        status='COMPLETED', trial_uuid=trial,
                        config={'collection_protocol_version':'test'})
        db.add(m)
        db.flush()
        sample = OdorSample(owner_id=bob.id, measurement_id=m.id, display_name=XSS_LABEL,
                            mode='SIMULATED', folder='simulation/fixture', process_status='COMPLETE',
                            finalized=True, raw_sha256=hashlib.sha256(raw).hexdigest())
        db.add(sample)
        db.flush()
        job = InferenceResult(requested_by=bob.id, sample_id=sample.id, idempotency_key=uuid.uuid4().hex,
                              status='SUCCEEDED', task='COFFEE')
        db.add(job)
        db.commit()
        return bob.id, m.id, sample.id, job.id


def test_access_scope_and_csrf(lab):
    app, client, settings, credentials = lab
    bob_id, mid, sid, jid = sample_for_bob(app, settings)
    assert client.get('/api/v1/samples/' + sid).status_code == 401
    bob_headers, _ = login(client, credentials, 'bobby')
    person = client.post('/api/v1/persons', headers=bob_headers,
                         json={'display_name':XSS_LABEL, 'consent':True}).json()
    assert person['display_name'] == XSS_LABEL
    assert client.get('/api/v1/samples/' + sid).json()['display_name'] == XSS_LABEL
    alice_headers, _ = login(client, credentials, 'alice')
    assert client.get('/api/v1/admin/dashboard').status_code == 403
    for endpoint in (f'/persons/{person["id"]}', f'/persons/{person["id"]}/reference-options',
                     f'/samples/{sid}', f'/samples/{sid}/inferences', f'/inferences/{jid}', f'/measurements/{mid}'):
        assert client.get('/api/v1'+endpoint).status_code == 404, endpoint
    assert client.patch(f'/api/v1/samples/{sid}', headers=alice_headers, json={'display_name':'test'}).status_code == 404
    assert client.request('DELETE', f'/api/v1/persons/{person["id"]}', headers=alice_headers, json={}).status_code == 404
    assert client.post(f'/api/v1/samples/{sid}/inferences', headers=alice_headers,
                       json={'task':'COFFEE','idempotency_key':uuid.uuid4().hex}).status_code == 404
    assert client.get(f'/api/v1/admin/samples/{sid}/export').status_code == 403
    assert client.post('/api/v1/persons', headers={'X-CSRF-Token':'invalid'}, json={'display_name':'test','consent':True}).status_code == 403
    denied = {**alice_headers, 'Origin':'https://other.test'}
    assert client.post('/api/v1/persons', headers=denied, json={'display_name':'test','consent':True}).status_code == 403
    admin_headers, _ = login(client, credentials, 'opsadmin')
    assert client.get(f'/api/v1/admin/samples/{sid}/export').content == b'phase,value\nBASELINE,1\n'
    assert client.patch(f'/api/v1/admin/users/{bob_id}/status', headers=admin_headers, json={'status':'DISABLED'}).status_code == 200
    assert client.get('/api/docs').status_code == 404
    assert client.get('/api/openapi.json').status_code == 404


def test_session_lifecycle(lab):
    app, client, _, credentials = lab
    headers, reply = login(client, credentials, 'alice')
    cookie = reply.headers['set-cookie'].lower()
    assert all(flag in cookie for flag in ('secure','httponly','samesite=strict'))
    original = client.cookies.get(COOKIE)
    out = client.post('/api/v1/auth/logout', headers=headers, json={})
    assert out.status_code == 200 and 'secure' in out.headers['set-cookie'].lower()
    client.cookies.set(COOKIE,original)
    assert client.get('/api/v1/auth/me').status_code == 401
    headers, _ = login(client, credentials, 'alice')
    with app.state.sessions() as db:
        db.execute(update(AuthSession).values(expires_at=int(time.time())-5))
        db.commit()
    assert client.get('/api/v1/auth/me').status_code == 401
    login(client, credentials, 'alice')
    another = client.cookies.get(COOKIE)
    headers, _ = login(client, credentials, 'alice')
    assert client.post('/api/v1/auth/change-password', headers=headers, json={
        'current_password':credentials['alice']['password'],'new_password':secrets.token_urlsafe(24)}).status_code == 200
    client.cookies.set(COOKIE, another)
    assert client.get('/api/v1/auth/me').status_code == 401
    login(client, credentials, 'bobby')
    bob_token = client.cookies.get(COOKIE)
    headers, _ = login(client, credentials, 'opsadmin')
    with app.state.sessions() as db:
        bob = db.scalar(select(User).where(User.username=='bobby'))
        assert bob.password_hash.startswith('$argon2id$')
        bob_id = bob.id
    assert client.patch(f'/api/v1/admin/users/{bob_id}/status', headers=headers, json={'status':'DISABLED'}).status_code == 200
    client.cookies.clear()
    client.cookies.set(COOKIE,bob_token)
    assert client.get('/api/v1/auth/me').status_code == 401


def test_limits_and_audit(lab):
    app, client, settings, credentials = lab
    assert client.get('/api/v1/test-error').status_code == 500
    assert PRIVATE_TEXT not in client.get('/api/v1/test-error').text
    headers = {'Content-Type':'application/json'}
    body = b'{' + b' '*MAX_REQUEST_BYTES + b'}'
    assert client.post('/api/v1/auth/login', content=body, headers=headers).status_code == 413
    assert client.post('/api/v1/auth/login', content=iter((body[:8000],body[8000:])),headers=headers).status_code == 413
    assert client.post('/api/v1/auth/login', json={**credentials['alice'],'secret_extra':PRIVATE_TEXT}).status_code == 422
    for i in range(13):
        reply=client.post('/api/v1/auth/login', headers={'X-Forwarded-For':f'192.0.2.{i+1}'},
                          json={**credentials['alice'],'password':PRIVATE_TEXT})
        assert reply.status_code == (401 if i < 12 else 429)
    with app.state.limiter.lock:
        assert len(app.state.limiter.entries) <= 4096
    data = settings.log_path.read_text()
    assert data.count('security_event=LOGIN_FAILED') == 1
    assert 'security_event=RATE_LIMITED' in data
    assert PRIVATE_TEXT not in data and credentials['alice']['password'] not in data
    assert client.get('/api/v1/health').status_code == 200


def test_inference_busy_and_simulation(lab, monkeypatch):
    app, client, settings, credentials = lab
    _, _, sid, _ = sample_for_bob(app, settings)
    headers, _ = login(client, credentials, 'bobby')
    with monkeypatch.context() as patch:
        patch.setattr(app.state.ai.queue,'full',lambda: True)
        busy = client.post(f'/api/v1/samples/{sid}/inferences', headers=headers,
                           json={'task':'COFFEE','idempotency_key':uuid.uuid4().hex})
        assert busy.status_code == 409 and 'busy' in busy.json()['detail']
    for _ in range(15):
        assert client.get('/api/v1/device/status').status_code == 200
    assert client.post('/api/v1/device/actions', headers=headers,json={'action':'open'}).status_code == 200
    reply = client.post('/api/v1/measurements',headers=headers,json={'purpose':'COFFEE','idempotency_key':uuid.uuid4().hex})
    assert reply.status_code == 202 and reply.json()['status'] == 'CREATED'
    assert client.post('/api/v1/device/actions',headers=headers,json={'action':'close'}).status_code == 200
    assert client.get('/api/v1/device/status').json()['station_status'] == 'OFFLINE'


def test_backup_restore_and_audit(lab):
    app, client, settings, credentials = lab
    _, _, sid, _ = sample_for_bob(app, settings)
    headers, _ = login(client, credentials, 'opsadmin')
    created = client.post('/api/v1/admin/backups',headers=headers,json={})
    assert created.status_code == 200
    backup_id = created.json()['id']
    assert client.get(f'/api/v1/admin/backups/{backup_id}').status_code == 200
    restored = client.post(f'/api/v1/admin/backups/{backup_id}/restore',headers=headers,json={})
    assert restored.status_code == 200, restored.text
    config_path = Path(restored.json()['config_path'])
    config = json.loads(config_path.read_text())
    archive = settings.backup_root/f'{backup_id}.zip'
    for p in (settings.database_path, archive, config_path, Path(config['database_path'])):
        assert stat.S_IMODE(p.stat().st_mode)==0o600
    with closing(sqlite3.connect(config['database_path'])) as db:
        assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
        assert db.execute('select count(*) from auth_sessions').fetchone()[0] == 0
        assert db.execute('select count(*) from odor_samples where id=?',(sid,)).fetchone()[0] == 1
    assert (Path(config['data_root'])/'simulation/fixture/raw.csv').read_bytes()==b'phase,value\nBASELINE,1\n'
    entries=settings.log_path.read_text()
    assert 'security_event=BACKUP_DOWNLOADED' in entries and 'security_event=BACKUP_RESTORED' in entries


def test_proxy_allowlist():
    for bad in ('*','0.0.0.0/0','192.168.0.2'):
        with pytest.raises(ValueError):
            Settings(trusted_proxy_ips=(bad,))


def test_telemetry_windows_use_device_time_and_preserve_gaps(lab, monkeypatch):
    app, client, _, credentials = lab
    login(client, credentials, 'alice')
    rows = [
        {'mono_s': second, 'tgs2602_voltage_v': second/1000, 'gas_resistance_ohm': 80000}
        for second in range(701) if second not in (110, 690)
    ]
    monkeypatch.setattr(app.state.station.gateway,'snapshot',lambda:{'phase':'MONITOR','history':rows})
    for window,expected_count in ((120,120),(600,599)):
        reply=client.get('/api/v1/device/status',params={'history_seconds': window})
        assert reply.status_code==200,reply.text
        data=reply.json()
        assert data['history_seconds']==window
        offsets=data['history_offsets_s']
        assert len(offsets)==expected_count and offsets[0]==-window and offsets[-1]==0
        assert -10 not in offsets
        assert all(len(c['values'])==len(offsets) for c in data['channels'])
        assert next(c for c in data['channels'] if c['key']=='gas')['value']==80
        assert next(c for c in data['channels'] if c['key']=='mq3_1')['value'] is None
    assert client.get('/api/v1/device/status?history_seconds=9999').status_code==422


def test_pwm_admin_only_requires_csrf_and_strict_integer(lab):
    _, client, _, credentials = lab
    endpoint='/api/v1/admin/device/pwm'
    payload={'pct':80,'idempotency_key':'pwm-auth-check'}
    headers,_=login(client,credentials,'alice')
    assert client.post(endpoint,json=payload,headers=headers).status_code==403
    assert 'pump_pwm' not in client.get('/api/v1/device/status').json()
    headers,_=login(client,credentials,'opsadmin')
    assert client.post(endpoint,json=payload).status_code==403
    assert client.post(endpoint,json=payload,headers={**headers,'Origin':'https://outside.test'}).status_code==403
    for invalid in (True,80.0,'80',0):
        assert client.post(endpoint,json={**payload,'pct':invalid},headers=headers).status_code==422
    assert client.post(endpoint,json=payload,headers=headers).status_code==409
