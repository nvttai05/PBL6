"""Versioned extension boundary. No built-in real algorithm or fixed feature size."""
import hashlib
import importlib
import json
import queue
import threading
import time
from typing import Protocol

from sqlalchemy import select
from ..models import InferenceResult, Measurement, OdorSample, Person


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
    instance=adapter_class(settings) if settings.ai_adapter=='plugin:product.ai_extensions.legacy_models:LegacyModelsAI' else adapter_class()
    for method in ('get_model_status','prepare_reference','verify','identify','detect_coffee'):
        if not callable(getattr(instance,method,None)):raise ValueError('AI plugin is missing '+method)
    return instance


class AIService:
    def __init__(self,settings,sessions):
        self.settings,self.sessions=settings,sessions
        self.adapter=load_adapter(settings)
        self.queue=queue.Queue(16);self.stop=threading.Event();self.stalled=False
        self.submit_lock=threading.Lock()
        with sessions() as db:
            for row in db.scalars(select(InferenceResult).where(InferenceResult.status.in_(('PENDING','RUNNING')))):
                row.status='FAILED';row.payload={'reason':'BACKEND_INTERRUPTED'};row.finished_at=int(time.time())
            db.commit()
        self.worker=threading.Thread(target=self._run,daemon=True,name='product-ai');self.worker.start()

    def status(self):
        return {t:self.adapter.get_model_status(t) for t in ('IDENTIFICATION','VERIFICATION','COFFEE','REFERENCE')}

    def sample_input(self,db,sample):
        m=db.get(Measurement,sample.measurement_id)
        folder=(self.settings.data_root/sample.folder).resolve()
        if not folder.is_relative_to(self.settings.data_root.resolve()):raise ValueError('Invalid asset path')
        raw=folder/'raw.csv'
        if not sample.finalized or sample.process_status!='COMPLETE':raise ValueError('Sample is not complete/finalized')
        if hashlib.sha256(raw.read_bytes()).hexdigest()!=sample.raw_sha256:raise ValueError('Raw hash mismatch')
        metadata=json.loads((folder/'metadata.json').read_text(encoding='utf-8'))
        if not metadata.get('export_finalized') or metadata.get('trial_id')!=m.trial_uuid:raise ValueError('Invalid export metadata')
        return {'id':sample.id,'person_id':sample.reference_person_id,'raw_path':str(raw),
            'metadata':metadata,'raw_sha256':sample.raw_sha256,'config':m.config,
            'phase_intervals':metadata.get('intervals',[]),'collection_protocol_version':m.config['collection_protocol_version'],
            'mode':sample.mode,'qc':sample.qc}

    def submit(self,owner,sample,task,target,key):
        with self.submit_lock,self.sessions() as db:
            previous=db.scalar(select(InferenceResult).where(InferenceResult.requested_by==owner.id,InferenceResult.idempotency_key==key))
            if previous:
                if (previous.sample_id,previous.task,previous.target_person_id)!=(sample.id,task,target):raise ValueError('Idempotency key reused')
                return previous
            if self.stalled or self.queue.full():raise ValueError('AI worker is busy; retry later')
            row=InferenceResult(sample_id=sample.id,requested_by=owner.id,task=task,target_person_id=target,idempotency_key=key)
            db.add(row);db.commit();self.queue.put_nowait(row.id);return row

    def _compute(self,identifier):
        with self.sessions() as db:
            row=db.get(InferenceResult,identifier);sample=db.get(OdorSample,row.sample_id)
            info=self.adapter.get_model_status(row.task)
            if info.get('status')!='READY':return 'MODEL_NOT_CONFIGURED',info,False
            query=self.sample_input(db,sample)
            person=db.get(Person,row.target_person_id) if row.target_person_id else None
            if row.task in ('VERIFICATION','REFERENCE') and (not person or not person.consent or person.status!='ACTIVE'):
                return 'UNAVAILABLE',{'reason':'PERSON_REVOKED'},False
            refs=[]
            if row.task in ('VERIFICATION','IDENTIFICATION'):
                rows=db.scalars(select(OdorSample).where(OdorSample.reference_status=='REGISTERED',OdorSample.mode==sample.mode))
                for r in rows:
                    p=db.get(Person,r.reference_person_id)
                    # Access scope is checked again at execution, including newly revoked consent.
                    if not p or not p.consent or p.status!='ACTIVE' or p.owner_id!=sample.owner_id:continue
                    if row.task=='VERIFICATION' and p.id!=row.target_person_id:continue
                    if r.id==sample.id or r.raw_sha256==sample.raw_sha256:continue
                    refs.append(self.sample_input(db,r))
                if not refs:return 'NO_REFERENCE',{'reason':'No usable reference in permitted gallery'},False
            if row.task=='COFFEE':result=self.adapter.detect_coffee(query)
            elif row.task=='VERIFICATION':result=self.adapter.verify(query,row.target_person_id,refs)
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
                json.dumps(result,allow_nan=False)
                return result['status'],{**result,'model_version':info.get('model_version'),
                    'preprocessing_version':info.get('preprocessing_version'),
                    'raw_sha256':sample.raw_sha256,'collection_protocol_version':query['collection_protocol_version']},bool(info.get('synthetic'))
            decision=result.get('decision')
            allowed={'IDENTIFICATION':{'MATCHED','UNKNOWN','RANKED_ONLY','UNCERTAIN'},'VERIFICATION':{'VERIFIED','NOT_VERIFIED','SIMILARITY_ONLY','UNCERTAIN'},'COFFEE':{'DETECTED','NOT_DETECTED'},'REFERENCE':{None}}
            if decision not in allowed[row.task]:raise ValueError('Invalid adapter decision')
            payload={**result,'model_version':info.get('model_version'),'preprocessing_version':info.get('preprocessing_version'),
                'raw_sha256':sample.raw_sha256,'collection_protocol_version':query['collection_protocol_version'],
                'reference_snapshot':[{'sample_id':r['id'],'person_id':r['person_id'],'raw_sha256':r['raw_sha256']} for r in refs]}
            # JSON/finite validation avoids persisting NaN or arbitrary objects.
            json.dumps(payload,allow_nan=False)
            return 'SUCCEEDED',payload,bool(info.get('synthetic'))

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
                    except Exception as e:outcome.append(('FAILED',{'reason':type(e).__name__,'message':str(e)},False))
                if self.stalled:outcome=[('FAILED',{'reason':'ADAPTER_STALLED'},False)]
                else:
                    worker=threading.Thread(target=invoke,daemon=True);worker.start();worker.join(self.settings.ai_timeout_s)
                    if worker.is_alive():self.stalled=True;outcome=[('FAILED',{'reason':'ADAPTER_TIMEOUT'},False)]
                status,payload,synthetic=outcome[0]
                with self.sessions() as db:
                    row=db.get(InferenceResult,identifier);row.status=status;row.payload=payload;row.synthetic=synthetic;row.finished_at=int(time.time())
                    revoked=False
                    if status=='SUCCEEDED':
                        if row.target_person_id:
                            p=db.get(Person,row.target_person_id)
                            revoked=not p or not p.consent or p.status!='ACTIVE'
                        for ref in payload.get('reference_snapshot',[]):
                            s=db.get(OdorSample,ref['sample_id']);p=db.get(Person,ref['person_id'])
                            revoked=revoked or not s or s.reference_status!='REGISTERED' or not p or not p.consent
                        if revoked:
                            row.status='UNAVAILABLE';row.payload={'reason':'REFERENCE_OR_CONSENT_REVOKED_DURING_JOB'}
                    if row.task=='REFERENCE' and row.status=='SUCCEEDED':
                        sample=db.get(OdorSample,row.sample_id)
                        person=db.get(Person,sample.reference_person_id) if sample.reference_person_id else None
                        if (sample.reference_status=='REGISTERED' and sample.reference_person_id==row.target_person_id
                                and person and person.consent and person.status=='ACTIVE'):
                            sample.qc={**sample.qc,'ai_ready':True,'feature_artifact':payload,'model_version':payload.get('model_version')}
                        else:
                            row.status='UNAVAILABLE';row.payload={'reason':'REFERENCE_CHANGED_OR_REVOKED_DURING_JOB'}
                    db.commit()
            except Exception:
                self.stalled=True
            finally:self.queue.task_done()

    def close(self):
        self.stop.set();self.worker.join(self.settings.ai_timeout_s+1)
        close=getattr(self.adapter,'close',None)
        if callable(close):close()
