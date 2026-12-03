import hashlib
import sys
import time

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect, select, text

from product.backend.cli import bootstrap_admin
from product.backend.config import Settings
from product.backend.database import make_engine, migrate, sessions
from product.backend.main import create_app
from product.backend.models import AuthSession, User
from product.backend.security import COOKIE
from conftest import signup, login


def test_registration_normalizes_and_does_not_leak_hash(client):
    response = client.post('/api/v1/auth/register', json={'username': 'Mixed.User', 'display_name': ' User ', 'password': 'test-password-123'})
    assert response.status_code == 201
    assert response.json()['username'] == 'mixed.user'
    assert response.json()['role'] == 'USER'
    assert 'password' not in response.text
    assert client.post('/api/v1/auth/register', json={'username':'mixed.user','display_name':'Other','password':'test-password-123'}).status_code == 409


@pytest.mark.parametrize('extra', [{'role':'ADMIN'}, {'status':'ACTIVE'}, {'id':'arbitrary'}])
def test_registration_cannot_escalate(client, extra):
    r=client.post('/api/v1/auth/register', json={'username':'sampleuser','display_name':'Test','password':'test-password-123', **extra})
    assert r.status_code == 422
    assert 'test-password-123' not in r.text


def test_login_logout_csrf_and_hashed_session(client):
    signup(client)
    headers=login(client)
    token=client.cookies[COOKIE]
    assert client.get('/api/v1/auth/me').json()['user']['username']=='sampleuser'
    with client.app.state.sessions() as db:
        stored=db.get(AuthSession,hashlib.sha256(token.encode()).hexdigest())
        assert stored and stored.token_hash!=token
        assert db.scalar(select(User)).password_hash.startswith('$argon2')
    assert client.post('/api/v1/auth/logout',json={}).status_code==403
    assert client.post('/api/v1/auth/logout',json={},headers=headers).status_code==200
    assert client.get('/api/v1/auth/me').status_code==401


def test_cookie_flags_and_session_rotation(client):
    signup(client)
    r=client.post('/api/v1/auth/login',json={'username':'sampleuser','password':'test-password-123'})
    cookie=r.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=strict' in cookie
    old=client.cookies[COOKIE]
    login(client)
    assert client.cookies[COOKIE]!=old
    with client.app.state.sessions() as db:
        assert db.get(AuthSession,hashlib.sha256(old.encode()).hexdigest()) is None


def test_bad_password_and_expiry(client):
    signup(client)
    assert client.post('/api/v1/auth/login',json={'username':'sampleuser','password':'wrong-password-123'}).status_code==401
    login(client)
    with client.app.state.sessions() as db:
        row=db.scalar(select(AuthSession));row.expires_at=int(time.time())-1;db.commit()
    assert client.get('/api/v1/auth/me').status_code==401


def test_user_permissions_and_owner_only_profile(client):
    one=signup(client,'userone'); two=signup(client,'usertwo')
    headers=login(client,'userone')
    for path in ('/admin/dashboard','/admin/users','/admin/logs'):
        assert client.get('/api/v1'+path).status_code==403
    assert client.patch('/api/v1/admin/users/'+two['id']+'/status',json={'status':'DISABLED'},headers=headers).status_code==403
    assert client.patch('/api/v1/auth/me',json={'display_name':'Changed','id':two['id']},headers=headers).status_code==422
    assert client.patch('/api/v1/auth/me',json={'display_name':'Changed'},headers=headers).status_code==200
    with client.app.state.sessions() as db:
        assert db.get(User,two['id']).display_name=='Test User'
        assert db.get(User,one['id']).display_name=='Changed'


def test_admin_bootstrap_disable_revokes_session(client,settings):
    u=signup(client);login(client);old=client.cookies[COOKIE]
    bootstrap_admin(settings,'adminuser','Admin','admin-password-123')
    headers=login(client,'adminuser','admin-password-123')
    assert client.get('/api/v1/admin/dashboard').json()['accounts']==2
    r=client.patch('/api/v1/admin/users/'+u['id']+'/status',json={'status':'DISABLED'},headers=headers)
    assert r.status_code==200
    with client.app.state.sessions() as db:
        assert db.get(AuthSession,hashlib.sha256(old.encode()).hexdigest()) is None
    assert client.post('/api/v1/auth/login',json={'username':'sampleuser','password':'test-password-123'}).status_code==401
    with pytest.raises(ValueError):
        bootstrap_admin(settings,'sampleuser','Overwrite','new-password-123')


def test_password_change_revokes_every_session(client):
    signup(client); headers=login(client)
    r=client.post('/api/v1/auth/change-password',json={'current_password':'test-password-123','new_password':'new-password-123'},headers=headers)
    assert r.status_code==200 and client.get('/api/v1/auth/me').status_code==401
    login(client,password='new-password-123')


def test_origin_json_and_size_boundaries(client):
    signup(client);headers=login(client)
    assert client.patch('/api/v1/auth/me',json={'display_name':'Bad'},headers={**headers,'Origin':'https://evil.invalid'}).status_code==403
    assert client.post('/api/v1/auth/login',content='username=x',headers={'Content-Type':'application/x-www-form-urlencoded'}).status_code==415
    assert client.post('/api/v1/auth/login',content='x'*20000,headers={'Content-Type':'application/json'}).status_code==413


def test_limiter(client):
    client.app.state.limiter.limit=2
    payload={'username':'nonexistent','password':'test-password-123'}
    assert client.post('/api/v1/auth/login',json=payload).status_code==401
    assert client.post('/api/v1/auth/login',json=payload).status_code==401
    assert client.post('/api/v1/auth/login',json=payload).status_code==429


def test_migration_is_repeatable_and_persists(client,settings):
    signup(client)
    migrate(settings.database_path)
    engine=make_engine(settings.database_path)
    with engine.connect() as c:
        assert c.execute(text('SELECT count(*) FROM users')).scalar()==1
        assert c.execute(text('PRAGMA foreign_keys')).scalar()==1
        assert c.execute(text('SELECT version_num FROM alembic_version')).scalar()=='0002_workflows'
    assert {'users','auth_sessions','system_logs','settings','alembic_version','persons','odor_samples','measurements','inference_results','device_sessions'}<=set(inspect(engine).get_table_names())
    engine.dispose()


def test_preview_has_no_hardware_and_counts_are_real(client):
    signup(client);login(client)
    d=client.get('/api/v1/device/status').json()
    assert d['synthetic'] and not d['hardware_connected'] and not d['capturing']
    assert d['channels']==[] and d['station_status']=='OFFLINE'
    assert d['pump_pwm_pct']==0 and d['capabilities']['measurement']
    assert client.get('/api/v1/dashboard').json()['samples']==0
    assert all(v['status']=='MODEL_NOT_CONFIGURED' for v in client.get('/api/v1/models/status').json().values())


def test_hardware_mode_fails_closed_and_unimplemented_api_is_404(client):
    with pytest.raises(ValueError): Settings(mode='hardware')
    assert client.post('/api/v1/measurements',json={}).status_code==401
    assert client.get('/api/v1/not-a-route').status_code==404


def test_spa_static_and_unbuilt_frontend(client,settings):
    assert client.get('/login').status_code==503
    settings.frontend_path.mkdir()
    (settings.frontend_path/'index.html').write_text('<!doctype html><title>RoboNose</title>',encoding='utf-8')
    assert client.get('/app/account').status_code==200
    assert client.get('/api/v1/missing').status_code==404
