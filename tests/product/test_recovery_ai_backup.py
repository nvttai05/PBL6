from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid
import zipfile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, select

from conftest import signup, login
from test_workflows import until, start, done, person, inference
from product.backend.cli import bootstrap_admin
from product.backend.database import make_engine, migrate, sessions
from product.backend.main import create_app
from product.backend.models import AuthSession, DeviceSession, Measurement, OdorSample, User
from product.backend.services.backup import create_backup, restore_backup


def test_restart_reconciles_finalized_raw_pending_db_and_preserves_account(settings):
    cfg=replace(settings,baseline_s=1,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=1,recovery_s=1,simulation_speed=4)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));p=person(c)
        row=done(c,start(c,'ENROLLMENT',p['id']))
        assert row['status']=='COMPLETED'
        with c.app.state.sessions() as db:
            original=db.get(OdorSample,row['sample_id']);rawhash=original.raw_sha256
            db.delete(original);m=db.get(Measurement,row['id']);m.status='PENDING_SYNC';m.station_slot=1;db.commit()
    with TestClient(create_app(cfg)) as c:
        c.headers.update(login(c))
        restored=c.get('/api/v1/measurements/'+row['id']).json()
        assert restored['status']=='COMPLETED' and restored['sample_id']
        s=c.get('/api/v1/samples/'+restored['sample_id']).json()
        assert s['raw_sha256']==rawhash and s['reference_status']=='REGISTERED'
        assert c.app.state.station.state=='OFFLINE' and not c.app.state.station.gateway.session


def test_restart_does_not_resume_interrupted_collection(settings):
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as c:
        signup(c);c.headers.update(login(c));m=start(c);until(lambda:c.app.state.station.snapshot()['phase']=='BASELINE')
    with TestClient(create_app(settings)) as c:
        c.headers.update(login(c));row=c.get('/api/v1/measurements/'+m['id']).json()
        assert row['status']=='FAILED' and c.app.state.station.state=='OFFLINE'


def test_second_process_owner_refused(settings):
    migrate(settings.database_path)
    with TestClient(create_app(settings)):
        with pytest.raises(RuntimeError,match='in use'):
            with TestClient(create_app(settings)):pass


def test_backup_restore_validates_hashes_and_revokes_sessions(settings):
    cfg=replace(settings,baseline_s=1,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=1,recovery_s=1,simulation_speed=4)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));p=person(c);row=done(c,start(c,'ENROLLMENT',p['id']))
        assert row['status']=='COMPLETED';c.app.state.station.end()
        backup=create_backup(cfg)
    dest=cfg.backup_root.parent/'restored'
    config=json.loads(restore_backup(backup,dest).read_text())
    restored=replace(cfg,database_path=Path(config['database_path']),data_root=Path(config['data_root']),log_path=dest/'api.log')
    with TestClient(create_app(restored)) as c:
        c.headers.update(login(c))
        rows=c.get('/api/v1/samples').json();assert len(rows)==1
        with c.app.state.sessions() as db:
            sample=db.get(OdorSample,rows[0]['id']);assert hashlib.sha256((restored.data_root/sample.folder/'raw.csv').read_bytes()).hexdigest()==sample.raw_sha256
    with pytest.raises(ValueError,match='new or empty'):restore_backup(backup,dest)
    bad=cfg.backup_root/'corrupt.zip'
    with zipfile.ZipFile(backup) as src,zipfile.ZipFile(bad,'w') as out:
        for name in src.namelist():out.writestr(name,b'corrupt' if name=='database/product.sqlite3' else src.read(name))
    with pytest.raises(ValueError,match='hash mismatch'):restore_backup(bad,dest.parent/'rejected')


def test_zip_slip_rejected_before_any_extraction(settings,tmp_path):
    archive=tmp_path/'unsafe.zip';raw=b'evil'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('../outside.txt',raw)
        z.writestr('manifest.json',json.dumps({'schema':'robonose.product.backup.v1','files':{'../outside.txt':hashlib.sha256(raw).hexdigest()}}))
    with pytest.raises(ValueError,match='Unsafe'):restore_backup(archive,tmp_path/'dest')
    assert not (tmp_path/'outside.txt').exists()


def test_unconfigured_model_and_consent_revocation(settings):
    cfg=replace(settings,baseline_s=1,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=1,recovery_s=1,simulation_speed=4)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));p=person(c);ref=done(c,start(c,'ENROLLMENT',p['id']))
        result=inference(c,ref['sample_id'],'COFFEE');assert result['status']=='MODEL_NOT_CONFIGURED' and not result['synthetic']
        assert c.patch('/api/v1/persons/'+p['id'],json={'display_name':'An','consent':False}).status_code==200
        assert c.get('/api/v1/samples/'+ref['sample_id']).json()['reference_status']=='REVOKED'
        assert c.post('/api/v1/samples/'+ref['sample_id']+'/inferences',json={'task':'REFERENCE','target_person_id':p['id'],'idempotency_key':str(uuid.uuid4())}).status_code==409


def test_admin_configuration_maintenance_export_and_backup(settings):
    cfg=replace(settings,simulation_speed=4)
    migrate(cfg.database_path);bootstrap_admin(cfg,'adminuser','Admin','admin-password-123')
    with TestClient(create_app(cfg)) as c:
        c.headers.update(login(c,'adminuser','admin-password-123'))
        timing={'baseline_s':1,'wait_prepare_s':1,'wait_stabilize_s':1,'exposure_s':1,'recovery_s':1}
        assert c.patch('/api/v1/admin/settings',json=timing).status_code==200
        assert c.post('/api/v1/admin/device/actions',json={'action':'open'}).status_code==200
        until(lambda:c.app.state.station.state=='READY')
        assert c.post('/api/v1/admin/device/actions',json={'action':'clean','seconds':2}).status_code==200
        until(lambda:c.app.state.station.active_id is None)
        rows=c.get('/api/v1/measurements').json();assert rows[0]['purpose']=='MAINTENANCE' and rows[0]['status']=='CANCELLED'
        assert c.post('/api/v1/admin/backups',json={}).status_code==409
        row=done(c,start(c,'COFFEE'));assert row['status']=='COMPLETED'
        assert c.get('/api/v1/admin/samples/'+row['sample_id']+'/export').status_code==200
        assert c.post('/api/v1/admin/device/actions',json={'action':'close'}).status_code==200
        r=c.post('/api/v1/admin/backups',json={});assert r.status_code==200,r.text
        assert c.post('/api/v1/admin/backups/'+r.json()['id']+'/restore',json={}).status_code==200


def test_ack_timeout_latches_off_emulation(settings):
    from product.backend.adapters.hardware import HardwareAdapter
    a=HardwareAdapter(replace(settings,mode='emulation',command_timeout_s=2))
    try:
        a.open({'baseline_s':1,'exposure_s':1,'recovery_s':1});a.transport.drop_ack_verbs.add('START')
        with pytest.raises((RuntimeError,TimeoutError)):a.command('start','BASELINE')
        until(lambda:a.snapshot()['phase']=='ERROR')
        final=a.close()
        assert final['pump_pwm_pct']==0 and final['off_confirmed']
    finally:a.close()


def test_closed_fault_stays_offline_after_worker_ticks(settings):
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as c:
        station=c.app.state.station;station.open();station.gateway.simulate_fault()
        until(lambda:station.state=='FAULT');station.end();time.sleep(.2)
        assert station.state=='OFFLINE' and station.gateway.snapshot()['pump_pwm_pct']==0


def test_emulated_sensor_error_remains_null_and_quality_warns(settings):
    from product.backend.adapters.hardware import HardwareAdapter
    a=HardwareAdapter(replace(settings,mode='emulation'))
    try:
        a.open({'baseline_s':1,'exposure_s':1,'recovery_s':1});a.transport.sample_errors={'tgs2602':'ERROR'}
        until(lambda:a.snapshot().get('latest',{}).get('tgs2602_status')=='ERROR',timeout=5)
        assert a.snapshot()['latest']['tgs2602_voltage_v'] is None
        assert a.snapshot()['phase']=='MONITOR' # advisory sensor quality does not invent a measurement
    finally:a.close()


def test_slow_ai_never_blocks_station_and_timeout_fails_job(settings):
    from product.backend.services.ai import MockAI
    class SlowAI(MockAI):
        def detect_coffee(self, query):
            time.sleep(.25)
            return super().detect_coffee(query)
    cfg=replace(settings,baseline_s=1,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=1,recovery_s=1,simulation_speed=4,ai_adapter='mock',ai_timeout_s=.05)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));sample=done(c,start(c))['sample_id']
        c.app.state.ai.adapter=SlowAI()
        key=str(uuid.uuid4());body={'task':'COFFEE','idempotency_key':key}
        result=c.post('/api/v1/samples/'+sample+'/inferences',json=body).json()
        assert c.post('/api/v1/samples/'+sample+'/inferences',json=body).json()['id']==result['id']
        m=start(c,'COFFEE')
        row=until(lambda:(r if (r:=c.get('/api/v1/inferences/'+result['id']).json())['status']=='FAILED' else None))
        assert row['payload']['reason']=='ADAPTER_TIMEOUT'
        assert done(c,m)['status']=='COMPLETED'


def test_no_reference_and_bad_hash_are_explicit_failures(settings):
    cfg=replace(settings,baseline_s=1,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=1,recovery_s=1,simulation_speed=4,ai_adapter='mock')
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));m=done(c,start(c))
        assert inference(c,m['sample_id'],'IDENTIFICATION')['status']=='NO_REFERENCE'
        with c.app.state.sessions() as db:
            sample=db.get(OdorSample,m['sample_id']);sample.raw_sha256='0'*64;db.commit()
        result=inference(c,m['sample_id'],'COFFEE');assert result['status']=='FAILED'
        assert 'Raw hash mismatch' in result['payload']['message']


def test_emulated_sample_loss_faults_without_reconnect(settings):
    from product.backend.adapters.hardware import HardwareAdapter
    a=HardwareAdapter(replace(settings,mode='emulation'))
    try:
        a.open({'baseline_s':1,'exposure_s':1,'recovery_s':1});a.simulate_fault()
        until(lambda:a.snapshot()['phase']=='ERROR',timeout=8)
        final=a.close();assert final['pump_pwm_pct']==0
    finally:a.close()


def test_corrupt_pending_export_does_not_lock_station_forever(settings):
    cfg=replace(settings,baseline_s=1,wait_prepare_s=1,wait_stabilize_s=1,exposure_s=1,recovery_s=1,simulation_speed=4)
    migrate(cfg.database_path)
    with TestClient(create_app(cfg)) as c:
        signup(c);c.headers.update(login(c));row=done(c,start(c))
        with c.app.state.sessions() as db:
            sample=db.get(OdorSample,row['sample_id']);folder=cfg.data_root/sample.folder
            db.delete(sample);m=db.get(Measurement,row['id']);m.status='PENDING_SYNC';m.station_slot=1;db.commit()
        # Corrupt only this newly generated temporary test export, never repo data.
        (folder/'summary.json').write_text('{}',encoding='utf-8')
    with TestClient(create_app(cfg)) as c:
        c.headers.update(login(c));old=c.get('/api/v1/measurements/'+row['id']).json()
        assert old['status']=='FAILED' and 'Raw hash mismatch' in old['error']
        assert done(c,start(c))['status']=='COMPLETED'


def test_upgrade_stage1_database_preserves_existing_account(settings):
    from alembic import command
    from alembic.config import Config
    import product.backend.database as database
    settings.database_path.parent.mkdir(parents=True,exist_ok=True)
    engine=make_engine(settings.database_path)
    config=Config();config.set_main_option('script_location',str(Path(database.__file__).parent/'migrations'))
    with engine.connect() as connection:
        config.attributes['connection']=connection;command.upgrade(config,'0001_foundation')
    engine.dispose()
    bootstrap_admin(settings,'legacyadmin','Existing Admin','admin-password-123')
    migrate(settings.database_path)
    with TestClient(create_app(settings)) as c:
        c.headers.update(login(c,'legacyadmin','admin-password-123'))
        assert c.get('/api/v1/admin/dashboard').json()['accounts']==1
