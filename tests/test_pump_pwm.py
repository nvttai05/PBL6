from dataclasses import replace
from types import SimpleNamespace
import time

import pytest

from product.backend.adapters.hardware import HardwareAdapter
from product.backend.config import Settings
from product.backend.services.pump_pwm import PumpPwm
from robonose_s3.emulator import EmulatedTransport
from robonose_s3.usb_protocol import ProtocolError, validate_hello


BOUNDS=(70,90,5)


class LabGateway:
    def __init__(self):
        self.sent=[]
        self.session=SimpleNamespace(stop_requested=SimpleNamespace(is_set=lambda: False),request_stop=self.sent.append)

    def post_pwm(self,pct,identifier):
        self.sent.append((pct,identifier))
        return True


def sample(pct=80,revision=0,seq=10):
    s=dict(boot_id='boot',session_id='session',phase='MONITOR',context_epoch=1,pwm_revision=revision,pump_pwm_pct=pct)
    return {**s,'device_info':{'boot_id':'boot'},'pwm_profile':BOUNDS,'sample_count':seq,
            'pwm_heartbeat':True,'heartbeat_healthy':True,'pwm_scan_fresh':True,'pwm_scan':{**s,'seq':seq}}


@pytest.fixture
def controls():
    station=SimpleNamespace(settings=SimpleNamespace(update_root=None,mode='hardware',pump_pwm_bounds=BOUNDS),
                            state='READY',active_id=None,closing=False,gateway=LabGateway(),log=lambda *_: None)
    station.gateway.snapshot=lambda:sample()
    return station,PumpPwm(station)


def test_duplicate_invalid_and_start_while_pending(controls):
    station,pwm=controls
    for invalid in (True,70.0,0,71,95):
        with pytest.raises(ValueError):
            pwm.submit('admin','request-id',invalid)
    job=pwm.submit('admin','request-id',70)
    assert pwm.submit('admin','request-id',70)==job
    with pytest.raises(ValueError):
        pwm.submit('admin','request-id',80)
    pwm.tick(sample())
    assert station.gateway.sent==[(70,job['id'])]
    station.active_id='measure-or-clean'
    assert not pwm.before_start(sample(),station.active_id)
    ack=dict(host_id=job['id'],accepted=True,session_id='session',context_epoch=1,pwm_revision=1,pump_pwm_pct=70,barrier_seq=10)
    pwm.tick({**sample(),'pwm_reply':ack})
    assert pwm.latest.state=='PENDING'
    at_70={**sample(70,1,11),'pwm_reply':ack}
    pwm.tick(at_70)
    assert pwm.latest.applied==70
    assert not pwm.before_start(at_70,station.active_id)
    reset_id=station.gateway.sent[-1][1]
    ack.update(host_id=reset_id,pwm_revision=2,pump_pwm_pct=80,barrier_seq=12)
    assert not pwm.before_start({**sample(80,2,12),'pwm_reply':ack},station.active_id)
    assert pwm.before_start({**sample(80,2,13),'pwm_reply':ack},station.active_id)


def test_timeout_and_new_session_never_replays(controls):
    station,pwm=controls
    job=pwm.submit('admin','request-id',70)
    pwm.tick(sample())
    pwm.latest.expires=0
    pwm.tick(sample())
    assert pwm.latest.state=='FAILED'
    assert station.gateway.sent==[(70,job['id']),'PWM state unconfirmed']
    pwm.cancel()
    pwm.tick({**sample(),'session_id':'new'})
    assert station.gateway.sent==[(70,job['id']),'PWM state unconfirmed']


@pytest.mark.parametrize('new,allow',[(False,False),(True,False),(False,True),(True,True)])
def test_compatibility_byte_transport(tmp_path,monkeypatch,new,allow):
    import robonose_s3.serial_device as serial_device
    emulator=[]
    class Engine(__import__('robonose_s3.hardware',fromlist=['HardwareEngine']).HardwareEngine):
        def __init__(self,cfg,clock,rec,opt,factory,**kwargs):
            em=EmulatedTransport(clock,pwm_profile=BOUNDS if new else None)
            emulator.append(em)
            super().__init__(cfg,clock,rec,opt,lambda:em,allow_pwm=allow)
    monkeypatch.setattr('robonose_s3.hardware.HardwareEngine',Engine)
    monkeypatch.setattr(serial_device,'open_serial_transport',lambda *_:pytest.fail('physical serial must not open'))
    gateway=HardwareAdapter(replace(Settings(),mode='hardware',hardware_enabled=True,serial_port='MOCK',
                                    data_root=tmp_path,command_timeout_s=5))
    try:
        gateway.open({'baseline_s':60,'exposure_s':120,'recovery_s':30})
        assert gateway.snapshot()['pump_pwm_pct']==80
        assert gateway.snapshot()['recovery_s']==30
        assert gateway.post_pwm(70,'test-job')
        result=gateway.wait(lambda s:(s.get('pwm_reply') or {}).get('host_id')=='test-job',timeout=6)
        assert result['pwm_reply']['accepted']==(new and allow)
        if new and allow:
            gateway.wait(lambda s:s.get('pwm_scan_fresh') and s['pwm_scan']['pump_pwm_pct']==70,timeout=4)
            assert gateway.snapshot()['heartbeat_healthy']
            assert gateway.post_pwm(80,'test-reset')
            gateway.wait(lambda s:(s.get('pwm_reply') or {}).get('host_id')=='test-reset' and s['pump_pwm_pct']==80,timeout=5)
        else:
            assert all(b'SET_PWM' not in message for message in emulator[0].writes)
        assert gateway.command('start','BASELINE')['pump_pwm_pct']==80
    finally:
        final=gateway.close()
        assert final['off_confirmed']


def test_new_hello_rejects_wrong_revision_bounds_or_irq():
    clock=SimpleNamespace(now=time.monotonic)
    em=EmulatedTransport(clock,pwm_profile=BOUNDS)
    hello=em.hello()
    assert validate_hello(hello)
    for name,value in [('firmware_revision','usb_irq_handoff.v3'),('pump_pwm_step',3),
                       ('serial_irq_enabled_after_init',512),('pump_pwm_pct',70)]:
        with pytest.raises(ProtocolError):
            validate_hello({**hello,name:value})


@pytest.mark.parametrize('purpose',['COFFEE','MAINTENANCE'])
def test_station_before_start_resets_duty_with_real_queue(tmp_path,monkeypatch,purpose):
    from sqlalchemy import select
    from product.backend.cli import bootstrap_admin
    from product.backend.database import make_engine, migrate, sessions
    from product.backend.models import User
    from product.backend.services.measurement import StationService
    from robonose_s3 import serial_device

    transports=[]
    def transport(_):
        from robonose_s3.clock import Clock
        em=EmulatedTransport(Clock(),pwm_profile=BOUNDS)
        transports.append(em)
        return em
    monkeypatch.setattr(serial_device,'open_serial_transport',transport)
    settings=replace(Settings(),mode='hardware',hardware_enabled=True,serial_port='EMULATOR-ONLY',
                     database_path=tmp_path/'db.sqlite3',data_root=tmp_path/'data',
                     pump_pwm_bounds=BOUNDS)
    migrate(settings.database_path)
    bootstrap_admin(settings,'operator','Test operator','staging-test-password')
    engine=make_engine(settings.database_path)
    session_factory=sessions(engine)
    with session_factory() as db:
        operator=db.scalar(select(User).where(User.username=='operator'))
        db.expunge(operator)

    station=StationService(settings,session_factory)
    try:
        station.open()
        station.gateway.wait(lambda s: station.pwm.reason(s) is None,timeout=8)
        with station.lock:
            job=station.pwm.submit(operator.id,'first-test-pwm',70)
        station.gateway.wait(lambda s:station.pwm.latest.state=='APPLIED' and s['pump_pwm_pct']==70,timeout=7)
        assert station.pwm.latest.id==job['id']
        with station.lock:
            if purpose=='MAINTENANCE':
                station.clean(1,operator,'test-clean-1')
            else:
                station.create(operator,purpose,None,'','test-capture-1')
            with pytest.raises(ValueError):
                station.pwm.submit(operator.id,'second-test-pwm',75)
        phase='WAIT_NAME' if purpose=='MAINTENANCE' else 'BASELINE'
        snapshot=station.gateway.wait(lambda s:s['phase']==phase,timeout=10)
        assert snapshot['pump_pwm_pct']==80
        commands=[line.decode().strip().split()[3:] for line in transports[0].writes if line.startswith(b'@')]
        assert commands.index(['SET_PWM','70']) < commands.index(['SET_PWM','80'])
        assert commands.index(['SET_PWM','80']) < next(i for i, cmd in enumerate(commands) if cmd and cmd[0]=='START')
        assert any(row['phase']=='MONITOR' and row['pump_pwm_pct']==70 for row in snapshot['history'])
    finally:
        station.shutdown()
        engine.dispose()
