"""One station orchestrator. Only this worker advances the measurement workflow."""
from dataclasses import replace
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import threading
import time

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from robonose_s3.storage_layout import DatasetLease, trial_directory
from ..adapters.hardware import HardwareAdapter
from ..collection_protocol import collection_protocol
from ..models import DeviceSession, Measurement, OdorSample, Person, Setting, SystemLog
from .preview import CHANNELS
from .pump_pwm import PumpPwm
from ..update_gate import synced_flag

ACTIVE = ('CREATED', 'CAPTURING', 'FINALIZING', 'PENDING_SYNC')


class StationService:
    def __init__(self, settings, sessions):
        self.settings, self.sessions = settings, sessions
        self.gateway = HardwareAdapter(settings)
        self.result_led = None
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.active_id = None
        self.state = 'OFFLINE'
        self.error = None
        self.closing = False
        self.pwm = PumpPwm(self)
        self.sync_started = None
        self.config = {k:getattr(settings,k) for k in ('baseline_s','wait_prepare_s','wait_stabilize_s','exposure_s','recovery_s')}
        self.lease = DatasetLease(settings.database_path.parent / 'station-owner')
        try:
            self.reconcile()
            with self.sessions() as db:
                row=db.get(Setting,'measurement_config')
                if row: self.config.update(json.loads(row.value))
            self.thread=threading.Thread(target=self._run,name='product-measurements',daemon=True)
            self.thread.start()
        except Exception:
            self.lease.close()
            raise

    def log(self, message, action='DEVICE_EVENT', actor_id=None):
        with self.sessions() as db:
            db.add(SystemLog(actor_id=actor_id,action=action,message=message));db.commit()

    def open(self):
        with self.lock:
            if self.state in ('READY','BUSY','WARMING_UP'): return
            if self.closing: raise ValueError('Trạm đang đóng')
            if self.state == 'FAULT': raise ValueError('Phiên lỗi: kết thúc phiên, kiểm tra/reset thiết bị trước khi mở phiên mới')
            self.state='WARMING_UP'
            try:
                if self.settings.mode == 'hardware':
                    synced_flag(self.settings.update_root,'hardware-unconfirmed',True)
                self.gateway.open(self.config)
                s=self.gateway.session
                with self.sessions() as db:
                    if not db.get(DeviceSession,s.engine.recorder.session_id):
                        db.add(DeviceSession(id=s.engine.recorder.session_id,mode=s.mode,
                            path=str(s.engine.recorder.path.relative_to(self.settings.data_root)),
                            details={'config':self.config,'device':s.snapshot().get('device_info',{})}))
                        db.commit()
                self.state='READY';self.error=None
            except Exception:
                self.state='FAULT';self.error='Không thể mở phiên thiết bị. Kiểm tra log tại Pi.'
                self.gateway.close('startup error')
                raise

    def create(self, owner, purpose, person_id, name, key, selection=None, model_key=None):
        if purpose not in ('ENROLLMENT','IDENTIFICATION','COFFEE','MAINTENANCE'):
            raise ValueError('Chức năng xác minh 1:1 đã bỏ')
        with self.lock, self.sessions() as db:
            existing=db.scalar(select(Measurement).where(Measurement.owner_id==owner.id,Measurement.idempotency_key==key))
            if existing:
                if existing.purpose!=purpose or existing.person_id!=person_id or existing.config.get('requested_model')!=model_key:
                    raise ValueError('Idempotency key đã dùng cho yêu cầu khác')
                return existing
            if purpose=='ENROLLMENT':
                person=db.get(Person,person_id)
                if not person or person.owner_id!=owner.id or not person.consent or person.status!='ACTIVE':
                    raise ValueError('Hồ sơ đăng ký chưa hợp lệ hoặc chưa đồng ý')
            elif person_id:
                raise ValueError('Query không được tự gắn làm mẫu tham chiếu')
            if self.state in ('OFFLINE',) and self.settings.mode=='simulation':
                self.open()
            if self.state!='READY' or self.active_id or self.closing:
                raise ValueError('Trạm chưa sẵn sàng hoặc đang bận')
            day=datetime.now(timezone(timedelta(hours=7))).strftime('%Y-%m-%d')
            counter=db.get(Setting,'counter:'+day)
            count=int(counter.value)+1 if counter else 1
            if counter: counter.value=str(count)
            else: db.add(Setting(key='counter:'+day,value=str(count)))
            m=Measurement(owner_id=owner.id,purpose=purpose,person_id=person_id,draft_name=name.strip(),
                auto_name=f'sample{count}_{day}',idempotency_key=key,station_slot=1,
                session_id=self.gateway.session.engine.recorder.session_id,
                config={**self.config,'collection_protocol_version':collection_protocol(self.config),'mode':self.settings.mode,
                        'simulation_speed':self.settings.simulation_speed,'user_workflow_version':'simple_user.v1',
                        'model_selection':selection,'requested_model':model_key})
            db.add(m)
            try: db.commit()
            except IntegrityError:
                db.rollback();raise ValueError('Trạm đang được sử dụng')
            if self.result_led is not None:
                self.result_led.begin(m.id, hardware=self.settings.mode=='hardware',
                                      identification=purpose=='IDENTIFICATION')
            self.active_id=m.id;self.state='BUSY'
            return m

    def cancel(self, identifier):
        with self.lock,self.sessions() as db:
            m=db.get(Measurement,identifier)
            if not m or m.status not in ('CREATED','CAPTURING'):
                raise ValueError('Lượt đã chốt hoặc không còn có thể hủy')
            m.cancel_requested=True;db.commit()
            if self.result_led is not None:
                self.result_led.clear(identifier)

    def clean(self, seconds, owner, key=None):
        # The core owns the filtered route in WAIT_NAME after ABORT. Keep the
        # maintenance raw as an ABORTED technical trial, never a reference.
        with self.lock,self.sessions() as db:
            m=self.create(owner,'MAINTENANCE',None,'Ve_sinh_'+str(int(time.time())),key or str(__import__('uuid').uuid4()))
            row=db.get(Measurement,m.id)
            if 'clean_seconds' in row.config and row.config['clean_seconds']!=seconds:
                raise ValueError('Khóa vệ sinh đã dùng với thời lượng khác')
            row.config={**row.config,'clean_seconds':seconds};db.commit()

    def configure(self, values):
        with self.lock:
            if self.active_id or self.state not in ('READY','OFFLINE'):
                raise ValueError('Chỉ đổi thời gian khi trạm không đo')
            updated={**self.config,**values}
            if self.state=='READY':
                self.gateway.command('configure '+','.join(str(updated[k]) for k in ('baseline_s','exposure_s','recovery_s')),'MONITOR')
            with self.sessions() as db:
                db.merge(Setting(key='measurement_config',value=json.dumps(updated)));db.commit()
            self.config=updated

    def end(self):
        with self.lock:
            self.closing=True
            if self.result_led is not None:
                self.result_led.clear()
            try:
                s=self.gateway.close()
                self.pwm.cancel()
                if self.active_id:
                    self._recover_one(self.active_id,'Kết thúc phiên khi đang đo')
                    self.active_id=None
                if self.gateway.session:
                    with self.sessions() as db:
                        ds=db.get(DeviceSession,self.gateway.session.engine.recorder.session_id)
                        if ds:
                            ds.status='ERROR' if s['writer']['error'] else 'CLOSED'
                            ds.details={**ds.details,'off_confirmed':s.get('off_confirmed'), 'last_snapshot':{k:s.get(k) for k in ('phase','pump_pwm_pct','valve_energized')}}
                            db.commit()
                if self.settings.mode=='hardware' and self.settings.update_root and s:
                    recorder=self.gateway.session.engine.recorder
                    if (s.get('off_confirmed') is True and recorder.done.is_set() and
                            not recorder.fault_reason and recorder.final_details.get('shutdown_drain_complete') is True):
                        synced_flag(self.settings.update_root,'hardware-unconfirmed',False)
                self.state='OFFLINE';return s
            finally: self.closing=False

    def shutdown(self):
        self.stop.set()
        self.thread.join(12)
        try: self.end()
        finally: self.lease.close()

    def _run(self):
        while not self.stop.wait(.04):
            try:
                with self.lock:
                    self.pwm.tick(self.gateway.snapshot())
                    if self.active_id: self._advance()
                    elif self.state in ('READY','WARMING_UP') and self.gateway.session:
                        snapshot=self.gateway.snapshot()
                        failed=snapshot.get('phase')=='ERROR'
                        if self.result_led is not None and (failed or self.gateway.session.finished.is_set()
                                                           or snapshot.get('writer',{}).get('error')):
                            self.result_led.clear()
                        if failed:
                            self.state='FAULT';self.error='Phiên thiết bị lỗi';self.log(self.error,'DEVICE_FAULT')
            except Exception as e:
                self.error='Lượt đo lỗi. Kiểm tra log phiên tại Pi.';self.state='FAULT'
                if self.result_led is not None:
                    self.result_led.clear()
                try:
                    self.gateway.close('product workflow fault')
                    self.pwm.cancel()
                    if self.active_id: self._recover_one(self.active_id,self.error)
                    self.log(type(e).__name__,'MEASUREMENT_FAULT')
                except Exception:
                    # Raw remains authoritative; restart reconcile retries pending records.
                    pass
                self.active_id=None

    def _advance(self):
        with self.sessions() as db:
            m=db.get(Measurement,self.active_id)
            if m.status=='CREATED':
                if m.cancel_requested:
                    # Finish a reset already sent to the MCU before releasing
                    # the reservation, without ever starting the cancelled trial.
                    if self.pwm.start and self.pwm.start['sent']:
                        if not self.pwm.before_start(self.gateway.snapshot(),m.id):
                            return
                    self.pwm.start=None
                    m.status='CANCELLED';m.station_slot=None;m.ended_at=int(time.time());db.commit()
                    self.active_id=None;self.state='READY';return
                if not self.pwm.before_start(self.gateway.snapshot(),m.id):
                    return
                s=self.gateway.command('start','BASELINE')
                m.trial_uuid=s['trial']['trial_id'];m.status='CAPTURING';db.commit()
                # Durable link lives outside raw/metadata, survives DB/finalize interruptions.
                self._manifest(m)
            s=self.gateway.snapshot();phase=s['phase']
            if s['writer']['error'] or phase=='ERROR' or self.gateway.session.finished.is_set():
                raise RuntimeError(s.get('fault') or s['writer']['error'] or 'Phiên thiết bị đã kết thúc')
            if m.purpose=='MAINTENANCE' and m.status=='CAPTURING':
                if phase=='BASELINE': self.gateway.command('abort','WAIT_NAME')
                s=self.gateway.snapshot()
                if s['phase']=='WAIT_NAME' and s.get('phase_elapsed_s',0)<m.config.get('clean_seconds',60):return
                m.cancel_requested=True;m.status='FINALIZING';db.commit()
            elif m.cancel_requested and m.status=='CAPTURING':
                self.gateway.command('abort','WAIT_NAME');m.status='FINALIZING';db.commit()
            elif phase=='WAIT_EXPOSURE':
                required=m.config['wait_prepare_s']+m.config['wait_stabilize_s']
                if s.get('phase_elapsed_s',0)>=required: self.gateway.command('expose','EXPOSURE')
            elif phase=='WAIT_RECOVERY': self.gateway.command('recover','RECOVERY')
            elif phase=='WAIT_FINISH':
                self.gateway.command('finish','WAIT_NAME');m.status='FINALIZING';db.commit()
            if self.gateway.snapshot()['phase']=='WAIT_NAME':
                self.gateway.command('name '+(m.draft_name or m.auto_name),'WAIT_NAME')
                self.gateway.command('next','MONITOR')
                m.status='PENDING_SYNC';db.commit()
                self.sync_started=time.monotonic()
            if m.status=='PENDING_SYNC':
                if self._finalize(m):
                    self.active_id=None;self.state='READY';self.sync_started=None
                elif self.sync_started and time.monotonic()-self.sync_started>30:
                    raise TimeoutError('Recorder finalized export timeout; raw retained for reconciliation')

    def _manifest(self,m):
        p=self.gateway.session.engine.recorder.path/'product-links'
        p.mkdir(exist_ok=True)
        value={k:getattr(m,k) for k in ('id','owner_id','person_id','purpose','trial_uuid','session_id','draft_name','auto_name','idempotency_key','config','created_at')}
        tmp=p/(m.id+'.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
        tmp.replace(p/(m.id+'.json'))

    def _finalize(self,m,interrupted=False):
        with self.sessions() as db:
            db.connection().exec_driver_sql('BEGIN IMMEDIATE')
            ds=db.get(DeviceSession,m.session_id)
            if not ds or not m.trial_uuid: return False
            base=(self.settings.data_root/ds.path).resolve()
            if not base.is_relative_to(self.settings.data_root.resolve()): raise ValueError('Invalid session path')
            live=self.gateway.session
            if live and live.engine.recorder.session_id==m.session_id and not live.finished.is_set():
                item=live.engine.recorder.trials.get(m.trial_uuid)
                if not item or not item.get('finalized') or not (item['directory']/'summary.json').is_file():return False
            try: folder=trial_directory(base,m.trial_uuid)
            except FileNotFoundError: return False
            meta=json.loads((folder/'metadata.json').read_text(encoding='utf-8'))
            if not meta.get('export_finalized') or not (folder/'summary.json').is_file(): return False
            digest=hashlib.sha256((folder/'raw.csv').read_bytes()).hexdigest()
            summary=json.loads((folder/'summary.json').read_text(encoding='utf-8'))
            if summary.get('raw_sha256')!=digest: raise ValueError('Raw hash mismatch')
            status=meta['status']
            existing=db.scalar(select(OdorSample).where(OdorSample.measurement_id==m.id))
            if not existing:
                ref=m.purpose=='ENROLLMENT' and status=='COMPLETE' and not m.cancel_requested
                person=db.get(Person,m.person_id) if ref else None
                ref=bool(ref and person and person.consent and person.status=='ACTIVE')
                invalid_reference=None
                if ref and self.settings.ai_adapter=='plugin:product.ai_extensions.gallery_z_bme:GalleryZBMEAI':
                    try:
                        from robonose_s3.rescnn64 import prepare_trial
                        contract=json.loads((Path(__file__).resolve().parents[3]/'BAN_GIAO_ROBONOSE_3_MODELS/shared_rescnn64/bundle_artifact.json').read_text(encoding='utf-8'))
                        prepare_trial(folder,baseline_warn=True,compatibility=contract['compatibility'])
                    except (ValueError,OSError,KeyError) as exc:
                        ref=False;invalid_reference='Mẫu đã lưu nhưng chưa đủ điều kiện đăng ký. Mẫu đăng ký cũ được giữ.'
                sample=OdorSample(measurement_id=m.id,owner_id=m.owner_id,
                    reference_person_id=m.person_id if ref else None,reference_status='REGISTERED' if ref else 'QUERY',
                    display_name=m.draft_name or m.auto_name,mode=meta['mode'],
                    folder=str(folder.relative_to(self.settings.data_root.resolve())),raw_sha256=digest,
                    process_status=status,finalized=True,qc={'quality':summary.get('quality'),'reasons':summary.get('quality_reasons',[]),'ai_ready':False})
                db.add(sample);db.flush()
                if invalid_reference:db.get(Measurement,m.id).error=invalid_reference
                if ref:
                    previous=list(db.scalars(select(OdorSample).where(OdorSample.reference_person_id==m.person_id,
                        OdorSample.mode==meta['mode'],OdorSample.reference_status=='REGISTERED',OdorSample.id!=sample.id)))
                    for old in previous:
                        old.reference_status='REVOKED';old.qc={**old.qc,'ai_ready':False}
                    db.add(SystemLog(actor_id=m.owner_id,action='AUTO_REFERENCE_REGISTERED',message=json.dumps({
                        'person_id':m.person_id,'sample_id':sample.id,'replaced_sample_ids':[r.id for r in previous]},ensure_ascii=False)))
            current=db.get(Measurement,m.id)
            current.status='CANCELLED' if m.cancel_requested else 'FAILED' if status!='COMPLETE' else 'COMPLETED'
            current.station_slot=None;current.ended_at=int(time.time())
            db.commit()
            if self.result_led is not None and current.status!='COMPLETED':
                self.result_led.clear(m.id)
            return True

    def _recover_one(self,identifier,error):
        with self.sessions() as db:
            m=db.get(Measurement,identifier)
            if not m:return
            try:
                if self._finalize(m,interrupted=True):return
            except (OSError,ValueError,KeyError) as exc:
                error += '; export unavailable: '+str(exc)
            m.status='FAILED';m.error=error;m.station_slot=None;m.ended_at=int(time.time());db.commit()

    def reconcile(self):
        # This process holds the OS lock; no live owner can be mistaken for a crashed one.
        # Rebuild missing sample rows only from known measurement/session links.
        # Never import historical training folders or infer identity from names.
        with self.sessions() as db:
            pending=list(db.scalars(select(Measurement).where(Measurement.status.in_(ACTIVE))))
            for ds in db.scalars(select(DeviceSession).where(DeviceSession.status=='ACTIVE')):
                ds.status='INTERRUPTED'
            db.commit()
        for m in pending:self._recover_one(m.id,'Backend interrupted; no automatic resume')

    def snapshot(self,admin=False,history_seconds=120):
        s=self.gateway.snapshot()
        result={'mode':{'simulation':'SIMULATED','emulation':'EMULATED','hardware':'HARDWARE'}[self.settings.mode],
            'synthetic':self.settings.mode!='hardware','station_status':self.state,'phase':s.get('phase') if s else None,
            'hardware_connected':bool(s and self.settings.mode=='hardware'),'capturing':bool(self.active_id),
            'timestamp':int(time.time()),'channels':[],'history_seconds':history_seconds,'history_offsets_s':[],'active_measurement_id':self.active_id,
            'message':self.error or ('Thiết bị sẵn sàng' if self.state=='READY' else 'Mở phiên để theo dõi tín hiệu'),
            'pump_pwm_pct':s.get('pump_pwm_pct',0) if s else 0,'valve_energized':s.get('valve_energized',False) if s else False,
            'air_path_commanded':s.get('air_path_commanded') if s else None,'quality':s.get('quality') if s else {},
            'config':self.config,'remaining_s':s.get('remaining_s') if s else None,
            'capabilities':{'measurement':True,'hardware':self.settings.hardware_enabled,'ai':True},
            'off_confirmed':s.get('off_confirmed') if s else None}
        if s:
            rows=s.get('history',())
            latest=rows[-1]['mono_s'] if rows else 0
            history=[row for row in rows if row['mono_s']>=latest-history_seconds]
            result['history_offsets_s']=[round(row['mono_s']-latest,3) for row in history]
            keys=['tgs2602_voltage_v','mq3_1_voltage_v','mq135_2_voltage_v','mq3_2_voltage_v','gas_resistance_ohm','temperature_c','humidity_pct','pressure_hpa']
            for spec,key in zip(CHANNELS,keys):
                values=[r.get(key) for r in history]
                if key=='gas_resistance_ohm':values=[v/1000 if v is not None else None for v in values]
                result['channels'].append(dict(key=spec[0],label=spec[1],source=spec[2],unit=spec[3],color=spec[6],value=values[-1] if values else None,values=values))
            if s['phase']=='WAIT_EXPOSURE':
                elapsed=s.get('phase_elapsed_s',0)
                result['remaining_s']=max(0,self.config['wait_prepare_s']+self.config['wait_stabilize_s']-elapsed)
                result['instruction']='Chuẩn bị vào vị trí' if elapsed<self.config['wait_prepare_s'] else 'Giữ đúng vị trí; vẫn đang ghi tín hiệu'
            if admin:result.update(device_info=s.get('device_info',{}),writer=s.get('writer'),heartbeat_healthy=s.get('heartbeat_healthy',s.get('simulated_heartbeat_healthy')),messages=list(self.gateway.messages)[-12:])
        if admin:result['pump_pwm']=self.pwm.status(s)
        return result
