"""Task-specific policy and immutable input snapshots for Product inference."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

from sqlalchemy import select

from ..collection_protocol import uses_score_phases
from ..models import Measurement, OdorSample, Person, Setting

MODE = {'simulation':'SIMULATED','emulation':'EMULATED','hardware':'HARDWARE'}
DEFAULT = {'IDENTIFICATION':'gallery','COFFEE':'v6a'}
MODELS = {
    'gallery':('IDENTIFICATION','Gallery Z+BME',None,None),
    'f2':('IDENTIFICATION','DSRM F2','dsrm_v2','response720.midpoint'),
    'j3':('IDENTIFICATION','J3','j3_55','j3.only_time.55.v2'),
    'v6a':('COFFEE','Cà phê V6A','coffee_top3','coffee.v6.review'),
}
PINS = {
    'j3_55':'098d6c2584f8212bb4465519d7c7de289363260bd096f568568a812fdd7d3cdb',
    'coffee_top3':'1853de351761032eefe7e5e19b76aedf00188fe3185fcec92a38e7ef3fb7d3e9',
    'dsrm_v2':'e5ac7a454838afde2224f76e2c58155a2be0d4e34cc6ea544d0187c512ad842f',
}
# Verify the original manifests and precisely the files loaded by the two workers.
RUNTIME_FILES = {
    'j3_55':('model/J3.json',
          *('j3/'+name+'.py' for name in ('__init__','calibration','config','features','pairwise_model','parameters','quality','session','signals'))),
    'dsrm_v2': ('dsrm/__init__.py','dsrm/preprocessing.py','artifacts/response720.json','models/F2.json'),
    'coffee_top3': (
        'coffee/__init__.py','coffee/features.py','coffee/features_v6.py','coffee/predict.py',
        'coffee/predict_v2.py','coffee/predict_v5.py','coffee/predict_v6.py','coffee/experiments/v6/fixed_model_v6.json',
        'robonose_s3/__init__.py','robonose_s3/coffee_detection/__init__.py','robonose_s3/config.py','robonose_s3/schema.py',
    ),
}
MAX_REFERENCES=30


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file,'sha256').hexdigest()


def row_setting(db,key):
    row=db.get(Setting,key)
    return json.loads(row.value) if row else None


def ref_entry(sample):
    return {'id':sample.id,'sha256':sample.raw_sha256,'person_id':sample.reference_person_id}


class Registry:
    def __init__(self,settings,adapter):
        self.settings=settings
        self.adapter=adapter
        self.mode=MODE[settings.mode]
        self.root=settings.model_extension_root
        self.worker_lock=threading.Lock()
        self.available={}
        for bundle in PINS:
            try:
                self.check_bundle(bundle)
                self.available[bundle]=True
            except (OSError,ValueError,TypeError):
                self.available[bundle]=False

    def check_bundle(self,bundle):
        if not self.root:
            raise ValueError('Bộ model mở rộng chưa được cài')
        root=(self.root/bundle).resolve(strict=True)
        if not root.is_relative_to(self.root):
            raise ValueError('Đường dẫn bundle không hợp lệ')
        manifest=root/'SHA256SUMS.json'
        if sha(manifest)!=PINS[bundle]:
            raise ValueError('Manifest model không khớp')
        hashes=json.loads(manifest.read_bytes())
        for name in RUNTIME_FILES[bundle]:
            path=(root/name).resolve(strict=True)
            if not path.is_relative_to(root) or sha(path)!=hashes.get(name):
                raise ValueError('Artifact model không khớp')
        return root

    def model_info(self,key):
        if key not in MODELS:
            return {'status':'UNAVAILABLE','reason':'MODEL_RETIRED'}
        task,label,bundle,preprocessing=MODELS[key]
        if not bundle:
            return {**self.adapter.get_model_status(task),'label':label}
        fingerprint=PINS[bundle]
        return {'status':'READY' if self.available.get(bundle) else 'MODEL_NOT_CONFIGURED',
                'model_version':key+':'+fingerprint[:16],'preprocessing_version':preprocessing,
                'pipeline_fingerprint':fingerprint,'synthetic':False,'label':label}

    def policy(self,db):
        stored=row_setting(db,'product_model_policy') or {}
        identity=stored.get('IDENTIFICATION',{}).get('default')
        return {
            'IDENTIFICATION':{'enabled':['gallery','f2','j3'],'default': identity if identity in ('gallery','f2') else 'gallery'},
            'COFFEE':{'enabled':['v6a'],'default':'v6a'},
        }

    def gallery(self,db,owner,mode):
        return list(db.scalars(select(OdorSample).join(Person,Person.id==OdorSample.reference_person_id)
            .where(OdorSample.owner_id==owner,Person.owner_id==owner,OdorSample.mode==mode,
                   OdorSample.reference_status=='REGISTERED',OdorSample.finalized.is_(True),
                   OdorSample.process_status=='COMPLETE',Person.status=='ACTIVE',Person.consent.is_(True))
            .order_by(Person.id,OdorSample.id)))

    def j3_groups(self,db,owner):
        pairs=db.execute(select(OdorSample,Measurement.session_id).join(Measurement,Measurement.id==OdorSample.measurement_id).join(
            Person,Person.id==OdorSample.reference_person_id).where(
            OdorSample.owner_id==owner,Person.owner_id==owner,OdorSample.mode=='HARDWARE',
            OdorSample.reference_status=='REGISTERED',OdorSample.finalized.is_(True),
            OdorSample.process_status=='COMPLETE',Person.status=='ACTIVE',Person.consent.is_(True),
            Measurement.session_id.is_not(None)).order_by(Person.id,OdorSample.id))
        groups={}
        for sample,session in pairs:
            groups.setdefault(session,[]).append(sample)
        return {session:rows for session,rows in groups.items()
                if 2<=len(rows)<=MAX_REFERENCES and len({r.reference_person_id for r in rows})==len(rows)}

    def choices(self,db,task,owner=None,device_session=None):
        policy=self.policy(db)[task]
        options=[]
        for key in policy['enabled']:
            info=self.model_info(key)
            ready=info['status']=='READY'
            reason=None if ready else 'Model chưa sẵn sàng'
            extra={}
            if key=='j3' and ready:
                groups=self.j3_groups(db,owner) if self.mode=='HARDWARE' else {}
                refs=groups.get(device_session,[])
                ready=bool(groups)
                reason=None if ready else 'Cần ít nhất hai mẫu đăng ký trong cùng phiên phần cứng'
                extra={'ready_new':bool(refs),'people':[db.get(Person,r.reference_person_id).display_name for r in refs]}
            options.append({'key':key,'label':info['label'],'ready':ready,'reason':reason,**extra})
        return {'default':policy['default'],'options':options}

    def snapshot(self,db,owner,task,key=None,query=None,*,device_session=None):
        if task not in DEFAULT:
            if key:
                raise ValueError('Lượt đăng ký không chọn model')
            return {}
        mode=query.mode if query else self.mode
        choice=self.choices(db,task,owner,device_session)
        key=key or choice['default']
        info=self.model_info(key) if key in MODELS and MODELS[key][0]==task else None
        option=next((option for option in choice['options'] if option['key']==key),None)
        if not option or not info or (not option['ready'] and key != DEFAULT[task]):
            raise ValueError(option['reason'] if option else 'Model không đúng tác vụ')
        profile={}
        if key=='j3':
            if query:
                source=db.get(Measurement,query.measurement_id)
                device_session=source.session_id if source else None
            available=self.j3_groups(db,owner).get(device_session)
            if mode!='HARDWARE' or not available:
                raise ValueError('J3 cần ít nhất 2 mẫu đăng ký hiện hành trong cùng phiên với mẫu đối sánh')
            if query and any(r.id==query.id or r.raw_sha256==query.raw_sha256 for r in available):
                raise ValueError('Mẫu đối sánh đang được dùng làm mẫu đăng ký J3')
            refs=[ref_entry(r) for r in available]
            profile={'device_session':device_session}
        else:
            refs=[ref_entry(s) for s in self.gallery(db,owner,mode)] if task=='IDENTIFICATION' else []
        if len(refs)>MAX_REFERENCES and key=='f2':
            raise ValueError('Gallery vượt giới hạn của model này')
        return {'model_key':key,'model_version':info.get('model_version'),
                'preprocessing_version':info.get('preprocessing_version'),
                'fingerprint':info.get('pipeline_fingerprint') or info.get('model_version'),
                'owner':owner,'mode':mode,'references':refs,**profile,
                'query':{'id':query.id,'sha256':query.raw_sha256} if query else None}

    def worker(self,key,request):
        try:
            root=self.check_bundle(MODELS[key][2])
        except (OSError,ValueError):
            return {'status':'UNAVAILABLE','reason':'PIPELINE_CHANGED_RESTART_REQUIRED'}
        timeout=max(.05,self.settings.ai_timeout_s*.8)
        if not self.worker_lock.acquire(blocking=False):
            return {'status':'UNAVAILABLE','reason':'MODEL_WORKER_BUSY'}
        try:
            command=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).with_name('model_worker.py')),str(root)],
                                   input=json.dumps({'model':key,**request}),capture_output=True,text=True,
                                   cwd=root,env={**os.environ,'OMP_NUM_THREADS':'1' ,'OPENBLAS_NUM_THREADS':'1'},timeout=timeout)
            return json.loads(command.stdout)
        except (subprocess.TimeoutExpired,ValueError,OSError):
            return {'status':'UNAVAILABLE','reason':'MODEL_WORKER_UNAVAILABLE'}
        finally:
            self.worker_lock.release()


def worker_input(db,service,sample):
    source=db.get(Measurement,sample.measurement_id)
    if (not source or source.config.get('simulation_speed',1)!=1 or
            not uses_score_phases(source.config)):
        raise ValueError('Mẫu không đúng giao thức Product đã duyệt')
    data=service.sample_input(db,sample)
    return {**data,'trial_id':source.trial_uuid}
