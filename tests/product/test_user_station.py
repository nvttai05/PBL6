from dataclasses import replace

from fastapi.testclient import TestClient
import pytest

from conftest import signup, login
from test_workflows import start, until
from product.backend.database import migrate
from product.backend.main import create_app


def test_user_session_controls_require_login_csrf_and_narrow_actions(client):
    assert client.post('/api/v1/device/actions',json={'action':'open'}).status_code==401
    signup(client);headers=login(client)
    assert client.post('/api/v1/device/actions',json={'action':'open'}).status_code==403
    client.headers.update(headers)
    for action in ('clean','fault','configure'):
        assert client.post('/api/v1/device/actions',json={'action':action}).status_code==422
    assert client.post('/api/v1/admin/device/actions',json={'action':'open'}).status_code==403
    assert client.patch('/api/v1/admin/settings',json={'baseline_s':1,'exposure_s':1,'recovery_s':1,'wait_prepare_s':1,'wait_stabilize_s':1}).status_code==403


@pytest.mark.parametrize('mode',['simulation','emulation'])
def test_user_opens_monitors_and_safely_closes_session(settings,mode):
    cfg=replace(settings,mode=mode)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c))
        assert c.get('/api/v1/device/status').json()['session_controls']=={'open':True,'close':False}
        opened=c.post('/api/v1/device/actions',json={'action':'open'})
        assert opened.status_code==200,opened.text
        assert opened.json()['station_status']=='READY' and opened.json()['pump_pwm_pct']==80
        session=c.app.state.station.gateway.session
        assert c.post('/api/v1/device/actions',json={'action':'open'}).status_code==200
        assert c.app.state.station.gateway.session is session
        status=c.get('/api/v1/device/status').json()
        assert status['session_controls']=={'open':False,'close':True}
        assert len(status['channels'])==8
        assert c.post('/api/v1/device/actions',json={'action':'close'}).status_code==200
        assert c.app.state.station.gateway.snapshot()['pump_pwm_pct']==0
        assert c.get('/api/v1/device/status').json()['station_status']=='OFFLINE'


def test_user_cannot_close_another_users_measurement_but_owner_can(settings):
    cfg=replace(settings,baseline_s=20)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c,'owneruser');c.headers.update(login(c,'owneruser'))
        m=start(c)
        until(lambda:c.app.state.station.snapshot()['phase']=='BASELINE')
        signup(c,'otheruser');c.headers.update(login(c,'otheruser'))
        assert not c.get('/api/v1/device/status').json()['session_controls']['close']
        assert c.post('/api/v1/device/actions',json={'action':'close'}).status_code==409
        assert c.app.state.station.active_id==m['id']
        c.headers.update(login(c,'owneruser'))
        assert c.get('/api/v1/device/status').json()['session_controls']['close']
        assert c.post('/api/v1/device/actions',json={'action':'close'}).status_code==200
        row=c.get('/api/v1/measurements/'+m['id']).json()
        assert row['status'] in ('FAILED','CANCELLED')
        assert c.app.state.station.state=='OFFLINE'
        assert c.app.state.station.gateway.snapshot()['pump_pwm_pct']==0
