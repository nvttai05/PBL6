"""Versioned extension boundary. No built-in real algorithm or fixed feature size."""
import hashlib
import importlib
from pathlib import Path
import json
import queue
import threading
import time
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from ..models import InferenceResult, Measurement, OdorSample, Person, User
from ..security import SecurityAudit
from ..update_gate import admission
from .registry import MODELS, Registry, worker_input
from . import j3_profile
from .result_led import RESULT_TASKS, logger as led_logger, result_pattern


class AIAdapter(Protocol):
    def get_model_status(self, task: str) -> dict: ...
    def prepare_reference(self, sample: dict, person_id: str) -> dict: ...
    def verify(self, query_sample: dict, target_person_id: str, references: list[dict]) -> dict: ...
    def identify(self, query_sample: dict, references: list[dict]) -> dict: ...
    def detect_coffee(self, query_sample: dict) -> dict: ...


class UnconfiguredAI:
    def get_model_status(self, task):return {'status':'MODEL_NOT_CONFIGURED','model_version':None,'synthetic':False}
    def prepare_reference(self, sample, person_id):return {'status':'MODEL_NOT_CONFIGURED'}
    def verify(self, query_sample, target_person_id, references):return {'status':'MODEL_NOT_CONFIGURED'}
    def identify(self, query_sample, references):return {'status':'MODEL_NOT_CONFIGURED'}
    def detect_coffee(self, query_sample):return {'status':'MODEL_NOT_CONFIGURED'}


class MockAI:
    """Tests plumbing only, does not inspect odor or claim genuine recognition."""
    def get_model_status(self,task):return {'status':'READY','model_version':'MOCK.integration.v1','synthetic':True}
    def prepare_reference(self,sample,person_id):return {'status':'SUCCEEDED','synthetic':True,'artifact':{'mock_sample_id':sample['id']}}
    def verify(self,query_sample,target_person_id,references):
        return {'decision':'SIMILARITY_ONLY','message':'MOCK: luồng xác minh đã hoạt động, không phải kết quả danh tính thật.','target_person_id':target_person_id}
    def identify(self,query_sample,references):
        return {'decision':'RANKED_ONLY','message':'MOCK: danh sách tham chiếu kiểm thử, không phải xếp hạng mùi thật.',
                'candidates':[{'person_id':r['person_id'],'sample_id':r['id']} for r in references]}
    def detect_coffee(self,query_sample):return {'decision':'DETECTED','message':'MOCK: nhánh kết quả kiểm thử; không kết luận có cà phê thật.'}


def load_adapter(settings):
    if settings.ai_adapter=='mock':return MockAI()
    if settings.ai_adapter=='unconfigured':return UnconfiguredAI()
    _,module,cls=settings.ai_adapter.split(':',2)
    adapter_class=getattr(importlib.import_module(module),cls)
    instance=adapter_class(settings) if settings.ai_adapter in ('plugin:product.ai_extensions.legacy_models:LegacyModelsAI','plugin:product.ai_extensions.gallery_z_bme:GalleryZBMEAI') else adapter_class()
    for method in ('get_model_status','prepare_reference','verify','identify','detect_coffee'):
        if not callable(getattr(instance,method,None)):raise ValueError('AI plugin is missing '+method)
    return instance


class AIService:
    def __init__(self,settings,sessions,result_led=None):
        self.settings,self.sessions=settings,sessions
        self.result_led=result_led
        self.adapter=load_adapter(settings)
        self.registry=Registry(settings,self.adapter)
        self.security_audit=SecurityAudit()
        self.queue=queue.Queue(16);self.stop=threading.Event();self.stalled=False
        self.submit_lock=threading.Lock()
        self.enqueued=set();self.auto_offset=0
        with sessions() as db:
            for row in db.scalars(select(InferenceResult).where(InferenceResult.status.in_(('PENDING','RUNNING')))):
                if row.idempotency_key.startswith('auto:') or row.request_config:
                    row.status='PENDING';row.payload={};row.finished_at=None
                else:
                    row.status='FAILED';row.payload={'reason':'BACKEND_INTERRUPTED'};row.finished_at=int(time.time())
            db.commit()
        self.worker=threading.Thread(target=self._run,daemon=True,name='product-ai');self.worker.start()
        self.automation=threading.Thread(target=self._automate,daemon=True,name='product-ai-workflow');self.automation.start()

    def status(self):
        return {**{t:self.adapter.get_model_status(t) for t in ('IDENTIFICATION','REFERENCE')},
                'COFFEE':self.registry.model_info('v6a')}

    def sample_input(self,db,sample):
        m=db.get(Measurement,sample.measurement_id)
        folder=(self.settings.data_root/sample.folder).resolve()
        if not folder.is_relative_to(self.settings.data_root.resolve()):raise ValueError('Invalid asset path')
        raw=(folder/'raw.csv').resolve()
        metadata_path=(folder/'metadata.json').resolve()
        if raw.parent!=folder or metadata_path.parent!=folder:raise ValueError('Invalid asset path')
        if not sample.finalized or sample.process_status!='COMPLETE':raise ValueError('Sample is not complete/finalized')
        with raw.open('rb') as stream:
            if hashlib.file_digest(stream,'sha256').hexdigest()!=sample.raw_sha256:raise ValueError('Raw hash mismatch')
        metadata=json.loads(metadata_path.read_text(encoding='utf-8'))
        if not metadata.get('export_finalized') or metadata.get('trial_id')!=m.trial_uuid:raise ValueError('Invalid export metadata')
        return {'id':sample.id,'person_id':sample.reference_person_id,'raw_path':str(raw),
            'metadata':metadata,'raw_sha256':sample.raw_sha256,'config':m.config,
            'phase_intervals':metadata.get('intervals',[]),'collection_protocol_version':m.config['collection_protocol_version'],
            'mode':sample.mode,'qc':{} if getattr(self.adapter,'prepare_existing',False) else sample.qc}

    def submit(self,owner,sample,task,target,key,selection=None,model_key=None,*,capture_id=None):
        try:
            with admission(self.settings.update_root):
                return self._submit(owner,sample,task,target,key,selection,model_key,capture_id)
        except BlockingIOError as error:
            raise ValueError('RoboNose đang bảo trì') from error

    def _submit(self,owner,sample,task,target,key,selection,model_key,capture_id=None):
        if task=='VERIFICATION':raise ValueError('Chức năng xác minh 1:1 đã bỏ; sử dụng nhận diện danh tính')
        with self.submit_lock,self.sessions() as db:
            previous=db.scalar(select(InferenceResult).where(InferenceResult.requested_by==owner.id,InferenceResult.idempotency_key==key))
            if previous:
                same_input=(previous.sample_id,previous.task,previous.target_person_id)==(sample.id,task,target)
                if not same_input or (selection is not None and previous.request_config!=selection) or (
                    selection is None and previous.request_config.get('requested_model')!=model_key
                ):
                    raise ValueError('Idempotency key reused')
                return previous
            if selection is None:
                selection=self.registry.snapshot(db,sample.owner_id,task,model_key,query=sample)
                if selection:
                    selection['requested_model']=model_key
            if task in ('IDENTIFICATION','COFFEE') and selection.get('model_key') not in MODELS:
                raise ValueError('Model cũ chỉ còn trong lịch sử. Hãy chọn model hiện hành.')
            if self.stalled or self.queue.full():raise ValueError('AI worker is busy; retry later')
            row=InferenceResult(sample_id=sample.id,requested_by=owner.id,task=task,target_person_id=target,idempotency_key=key,request_config=selection)
            db.add(row);db.commit()
            if self.result_led is not None and task in RESULT_TASKS:
                if capture_id is not None:
                    self.result_led.bind(capture_id,row.id)
                elif task=='COFFEE' and self.settings.mode=='hardware' and sample.mode=='HARDWARE':
                    self.result_led.begin_saved_coffee(sample.measurement_id,row.id)
            self.queue.put_nowait(row.id);self.enqueued.add(row.id);return row

    def _automate(self):
        while not self.stop.wait(.6):
            if self.stalled:continue
            try:
                # Durable PENDING jobs survive a restart; never resume acquisition here.
                with admission(self.settings.update_root), self.submit_lock,self.sessions() as db:
                    for row in db.scalars(select(InferenceResult).where(InferenceResult.status=='PENDING').order_by(InferenceResult.created_at).limit(32)):
                        if row.id not in self.enqueued and not self.queue.full():
                            self.queue.put_nowait(row.id);self.enqueued.add(row.id)
                with self.sessions() as db:
                    pairs=list(db.execute(select(OdorSample,Measurement).join(Measurement,Measurement.id==OdorSample.measurement_id)
                        .where(OdorSample.finalized.is_(True),OdorSample.process_status=='COMPLETE')
                        .order_by(OdorSample.created_at.desc(),OdorSample.id).offset(self.auto_offset).limit(64)))
                    self.auto_offset=self.auto_offset+64 if len(pairs)==64 else 0
                    # Prepare references before submitting query jobs. No UI tab is required.
                    pairs.sort(key=lambda pair:pair[0].reference_status!='REGISTERED')
                    for sample,m in pairs:
                        if self.stop.is_set() or self.queue.full():break
                        automatic=m.config.get('user_workflow_version')=='simple_user.v1'
                        if sample.reference_status=='REGISTERED':
                            if not automatic and not getattr(self.adapter,'prepare_existing',False):continue
                            person=db.get(Person,sample.reference_person_id)
                            if not person or not person.consent or person.status!='ACTIVE':continue
                            task='REFERENCE';target=person.id
                        elif automatic and m.purpose in ('IDENTIFICATION','COFFEE'):
                            task=m.purpose;target=None
                        else:continue
                        selection=m.config.get('model_selection') if task!='REFERENCE' else None
                        if task!='REFERENCE' and (not selection or selection.get('model_key') not in MODELS):
                            continue
                        status=(self.registry.model_info(selection['model_key']) if selection else
                                self.adapter.get_model_status(task))
                        if not selection and status.get('status')!='READY':continue
                        version=status.get('model_version') or 'configured'
                        key='auto:'+sample.id+':'+task+':'+hashlib.sha256(version.encode()).hexdigest()[:12] if task=='REFERENCE' else 'auto:'+m.id+':'+task
                        existing=db.scalar(select(InferenceResult.id).where(InferenceResult.requested_by==sample.owner_id,InferenceResult.idempotency_key==key))
                        if existing:continue
                        if task=='IDENTIFICATION' and (not selection or selection['model_key']=='gallery'):
                            refs=list(db.scalars(select(OdorSample).where(OdorSample.owner_id==sample.owner_id,OdorSample.mode==sample.mode,OdorSample.reference_status=='REGISTERED')))
                            pending=False
                            for ref in refs:
                                p=db.get(Person,ref.reference_person_id)
                                if not p or not p.consent or p.status!='ACTIVE':continue
                                ref_version=self.adapter.get_model_status('REFERENCE').get('model_version') or 'configured'
                                if ref_version in ref.qc.get('pipeline_artifacts',{}):continue
                                ref_key='auto:'+ref.id+':REFERENCE:'+hashlib.sha256(ref_version.encode()).hexdigest()[:12]
                                ref_job=db.scalar(select(InferenceResult).where(InferenceResult.sample_id==ref.id,InferenceResult.idempotency_key==ref_key))
                                if not ref_job or ref_job.status in ('PENDING','RUNNING'):pending=True
                            if pending:continue
                        owner=db.get(User,sample.owner_id)
                        if owner and owner.status=='ACTIVE':
                            if selection:
                                selection={**selection,'query':{'id':sample.id,'sha256':sample.raw_sha256}}
                            self.submit(owner,sample,task,target,key,selection or {},capture_id=m.id)
            except (ValueError,OSError,RuntimeError,SQLAlchemyError):
                # Persisted requests are revisited next tick, without losing raw or reopening COM.
                continue

    def _compute(self,identifier):
        with self.sessions() as db:
            row=db.get(InferenceResult,identifier);sample=db.get(OdorSample,row.sample_id)
            selection=row.request_config
            key=selection.get('model_key')
            if (row.task in ('IDENTIFICATION','COFFEE') and key not in MODELS) or row.task=='VERIFICATION':
                return 'UNAVAILABLE',{'reason':'MODEL_RETIRED'},False
            extended=key in ('f2','v6a')
            info=self.registry.model_info(key) if key else self.adapter.get_model_status(row.task)
            if selection and (sample.owner_id!=selection['owner'] or sample.mode!=selection['mode'] or
                              selection['query']!={'id':sample.id,'sha256':sample.raw_sha256}
                              or (info.get('pipeline_fingerprint') or info.get('model_version'))!=selection['fingerprint']):
                return 'UNAVAILABLE',{'reason':'MODEL_REQUEST_STALE'},False
            if info.get('status')!='READY':return 'MODEL_NOT_CONFIGURED',info,False
            query=self.sample_input(db,sample)
            person=db.get(Person,row.target_person_id) if row.target_person_id else None
            if row.task in ('VERIFICATION','REFERENCE') and (not person or not person.consent or person.status!='ACTIVE'):
                return 'UNAVAILABLE',{'reason':'PERSON_REVOKED'},False
            if key=='j3':
                try:
                    profile=j3_profile.match_references(db,self,selection,sample)
                    result=self.registry.worker('j3',{'operation':'predict','references':profile,
                                                    'query':j3_profile.worker_sample(query)})
                    if 'decision' not in result:
                        return 'UNAVAILABLE',result,False
                    for item in result['candidates']:
                        item['display_name']=db.get(Person,item['person_id']).display_name
                    return 'SUCCEEDED',{**result,'model_version':info['model_version'],
                        'reference_snapshot':[{'sample_id':r['id'],'person_id':r['person'],'raw_sha256':r['sha']}
                                              for r in profile]},False
                except (ValueError,OSError,KeyError):
                    return 'UNAVAILABLE',{'reason':'J3_PROFILE_OR_INPUT_STALE',
                        'message':'Kiểm tra phiên thu và mẫu đăng ký hiện hành cho J3.'},False
            refs=[]
            if row.task in ('VERIFICATION','IDENTIFICATION'):
                entries=selection.get('references') if selection else None
                rows=([db.get(OdorSample,x['id']) for x in entries] if entries is not None else
                      db.scalars(select(OdorSample).where(OdorSample.reference_status=='REGISTERED',OdorSample.mode==sample.mode)))
                expected={x['id']:x for x in entries or []}
                seen={sample.raw_sha256}
                for r in rows:
                    if not r or r.owner_id!=sample.owner_id or r.mode!=sample.mode or r.reference_status!='REGISTERED':
                        continue
                    item=expected.get(r.id)
                    if item and (item['sha256']!=r.raw_sha256 or item['person_id']!=r.reference_person_id):
                        continue
                    p=db.get(Person,r.reference_person_id)
                    # Access scope is checked again at execution, including newly revoked consent.
                    if not p or not p.consent or p.status!='ACTIVE' or p.owner_id!=sample.owner_id:continue
                    if row.task=='VERIFICATION' and p.id!=row.target_person_id:continue
                    if r.id==sample.id or r.raw_sha256 in seen:continue
                    if not extended and getattr(self.adapter,'prepare_existing',False) and info['model_version'] not in r.qc.get('pipeline_artifacts',{}):continue
                    try:
                        refs.append(worker_input(db,self,r) if extended else self.sample_input(db,r))
                        seen.add(r.raw_sha256)
                    except (ValueError,OSError,KeyError):continue
                if not refs:return 'NO_REFERENCE',{'reason':'No usable reference in permitted gallery'},False
            if extended:
                result=self.registry.worker(key,{'query':worker_input(db,self,sample),'references':refs})
            elif row.task=='REFERENCE':
                if sample.reference_status!='REGISTERED' or sample.reference_person_id!=person.id:
                    return 'UNAVAILABLE',{'reason':'REFERENCE_REVOKED'},False
                result=self.adapter.prepare_reference(query,person.id)
            else:result=self.adapter.identify(query,refs)
            if hashlib.sha256(__import__('pathlib').Path(query['raw_path']).read_bytes()).hexdigest()!=sample.raw_sha256:
                raise ValueError('Adapter modified raw')
            for reference in refs:
                if hashlib.sha256(__import__('pathlib').Path(reference['raw_path']).read_bytes()).hexdigest()!=reference['raw_sha256']:
                    raise ValueError('Adapter modified reference raw')
            if not isinstance(result,dict):raise ValueError('Adapter must return an object')
            if result.get('status') in ('UNAVAILABLE','NO_REFERENCE','MODEL_NOT_CONFIGURED','FAILED'):
                if result.get('reason') == 'PIPELINE_CHANGED_RESTART_REQUIRED':
                    self.security_audit.record('AI_MODEL_INTEGRITY_FAILURE')
                json.dumps(result,allow_nan=False)
                return result['status'],{**result,'model_version':info.get('model_version'),
                    'preprocessing_version':info.get('preprocessing_version'),
                    'raw_sha256':sample.raw_sha256,'collection_protocol_version':query['collection_protocol_version']},bool(info.get('synthetic'))
            decision=result.get('decision')
            allowed={'IDENTIFICATION':{'RANKED_ONLY','UNCERTAIN'},'COFFEE':{'DETECTED','NOT_DETECTED','UNCERTAIN'},'REFERENCE':{None}}
            if decision not in allowed[row.task]:raise ValueError('Invalid adapter decision')
            payload={**result,'model_version':info.get('model_version'),'preprocessing_version':info.get('preprocessing_version'),
                'raw_sha256':sample.raw_sha256,'collection_protocol_version':query['collection_protocol_version'],
                'reference_snapshot':[{'sample_id':r['id'],'person_id':r['person_id'],'raw_sha256':r['raw_sha256']} for r in refs]}
            for candidate in payload.get('candidates',[]):
                p=db.get(Person,candidate.get('person_id'))
                if p and p.owner_id==sample.owner_id and p.consent and p.status=='ACTIVE':candidate['display_name']=p.display_name
            # JSON/finite validation avoids persisting NaN or arbitrary objects.
            json.dumps(payload,allow_nan=False)
            return 'SUCCEEDED',payload,bool(info.get('synthetic'))

    def _notify_result_led(self, identifier):
        if self.result_led is None:
            return
        request=self.result_led.capture_for(identifier)
        if request is None:
            return
        capture_id,saved_sample=request
        pattern=None
        try:
            with self.sessions() as db:
                job=db.get(InferenceResult,identifier)
                sample=db.get(OdorSample,job.sample_id)
                measurement=db.get(Measurement,capture_id)
                requester=db.get(User,job.requested_by)
                if (sample and measurement and requester and job.task in RESULT_TASKS
                        and sample.measurement_id==capture_id and sample.mode=='HARDWARE'
                        and sample.finalized and sample.process_status=='COMPLETE'
                        and measurement.status=='COMPLETED'
                        and (job.task=='COFFEE' if saved_sample else measurement.purpose==job.task)
                        and sample.owner_id==measurement.owner_id and requester.status=='ACTIVE'
                        and (sample.owner_id==requester.id or (saved_sample and requester.role=='ADMIN'))):
                    pattern=result_pattern(job.status,job.payload,job.synthetic,task=job.task)
        except Exception as error:
            led_logger.error('result_led could not read committed result: %s',type(error).__name__)
        self.result_led.finish(capture_id,identifier,pattern)

    def _run(self):
        while not self.stop.is_set():
            try:identifier=self.queue.get(timeout=.1)
            except queue.Empty:continue
            try:
                with self.sessions() as db:
                    row=db.get(InferenceResult,identifier);row.status='RUNNING';db.commit()
                outcome=[]
                def invoke():
                    try:outcome.append(self._compute(identifier))
                    except Exception as e:
                        self.security_audit.record('AI_TASK_FAILED',type(e).__name__)
                        outcome.append(('FAILED',{'reason':'INFERENCE_FAILED','message':'Không thể xử lý mẫu. Kiểm tra log tại Pi.'},False))
                if self.stalled:outcome=[('FAILED',{'reason':'ADAPTER_STALLED'},False)]
                else:
                    worker=threading.Thread(target=invoke,daemon=True);worker.start();worker.join(self.settings.ai_timeout_s)
                    if worker.is_alive():self.stalled=True;outcome=[('FAILED',{'reason':'ADAPTER_TIMEOUT'},False)]
                status,payload,synthetic=outcome[0]
                with self.sessions() as db:
                    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
                    row=db.get(InferenceResult,identifier);row.status=status;row.payload=payload;row.synthetic=synthetic;row.finished_at=int(time.time())
                    revoked=False
                    if status=='SUCCEEDED':
                        if row.request_config.get('model_key')=='j3':
                            try:
                                sample=db.get(OdorSample,row.sample_id)
                                j3_profile.match_references(db,self,row.request_config,sample)
                                self.sample_input(db,sample)
                            except (ValueError,OSError,KeyError):
                                revoked=True
                        if row.target_person_id:
                            p=db.get(Person,row.target_person_id)
                            revoked=not p or not p.consent or p.status!='ACTIVE'
                        for ref in payload.get('reference_snapshot',[]):
                            s=db.get(OdorSample,ref['sample_id']);p=db.get(Person,ref['person_id'])
                            revoked=revoked or not s or s.reference_status!='REGISTERED' or s.raw_sha256!=ref['raw_sha256'] or s.reference_person_id!=ref['person_id'] or not p or not p.consent or p.status!='ACTIVE'
                        if revoked:
                            row.status='UNAVAILABLE';row.payload={'reason':'REFERENCE_OR_CONSENT_REVOKED_DURING_JOB'}
                    if row.task=='REFERENCE' and row.status=='SUCCEEDED':
                        sample=db.get(OdorSample,row.sample_id)
                        person=db.get(Person,sample.reference_person_id) if sample.reference_person_id else None
                        if (sample.reference_status=='REGISTERED' and sample.reference_person_id==row.target_person_id
                                and person and person.consent and person.status=='ACTIVE'):
                            version=payload.get('model_version')
                            artifacts={**sample.qc.get('pipeline_artifacts',{}),version:payload}
                            sample.qc={**sample.qc,'ai_ready':True,'pipeline_artifacts':artifacts,'model_version':version,
                                **({} if getattr(self.adapter,'prepare_existing',False) else {'feature_artifact':payload})}
                        else:
                            row.status='UNAVAILABLE';row.payload={'reason':'REFERENCE_CHANGED_OR_REVOKED_DURING_JOB'}
                    db.commit()
                self._notify_result_led(identifier)
            except Exception:
                self.stalled=True
            finally:
                with self.submit_lock:self.enqueued.discard(identifier)
                self.queue.task_done()

    def close(self):
        self.stop.set();self.automation.join(timeout=2);self.worker.join(self.settings.ai_timeout_s+1)
        close=getattr(self.adapter,'close',None)
        if callable(close):close()
