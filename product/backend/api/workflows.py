import hashlib
import json
from pathlib import Path
from typing import Literal
import uuid
from zipfile import BadZipFile

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select, func, or_, literal_column
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import DeviceSession, InferenceResult, Measurement, OdorSample, Person, SystemLog, User
from ..schemas import StrictInput
from ..security import admin_user, csrf_user, current_user, db_session
from ..services.backup import create_backup, restore_backup
from ..services import j3_profile
from ..lists import page

router=APIRouter(prefix='/api/v1')


class PersonInput(StrictInput):
    display_name: str = Field(min_length=1,max_length=100)
    consent: bool
    code: str = Field(default='',max_length=50)


class MeasureInput(StrictInput):
    model_key: str | None = Field(default=None,max_length=30)
    j3_candidate: bool = False
    purpose: str = Field(pattern='^(ENROLLMENT|IDENTIFICATION|COFFEE)$')
    person_id: str | None = None
    name: str = Field(default='',max_length=100)
    idempotency_key: str = Field(min_length=8,max_length=100)


class NameInput(StrictInput):
    display_name: str = Field(max_length=100)


class ReferenceSelection(StrictInput):
    sample_id: str = Field(min_length=36,max_length=36)


class ActionInput(StrictInput):
    action: str = Field(pattern='^(open|close|clean|fault)$')
    seconds: int = Field(default=60,ge=1,le=3600)


class L2Selection(StrictInput):
    session_id: str = Field(min_length=1,max_length=36)
    samples: dict[str, list[str]]
    preview: str | None = Field(default=None,min_length=64,max_length=64)


class UserSessionAction(StrictInput):
    action: str = Field(pattern='^(open|close)$')


class TimingInput(StrictInput):
    baseline_s: int = Field(ge=1,le=3600)
    wait_prepare_s: int = Field(ge=1,le=3600)
    wait_stabilize_s: int = Field(ge=1,le=3600)
    exposure_s: int = Field(ge=1,le=3600)
    recovery_s: int = Field(ge=1,le=3600)


class InferInput(StrictInput):
    model_key: str | None = Field(default=None,max_length=30)
    retry_job_id: str | None = Field(default=None,max_length=36)
    task: str = Field(pattern='^(REFERENCE|IDENTIFICATION|COFFEE)$')
    target_person_id: str | None = None
    idempotency_key: str = Field(min_length=8,max_length=100)


def owned(db,cls,identifier,user):
    row=db.get(cls,identifier)
    if not row or (user.role!='ADMIN' and row.owner_id!=user.id):raise HTTPException(404,'Không tìm thấy dữ liệu được phép truy cập')
    return row


def view(row,admin=False):
    result={c.name:getattr(row,c.name) for c in row.__table__.columns}
    if isinstance(row,InferenceResult) and row.status=='FAILED' and row.payload.get('message'):
        result['payload']={**row.payload,'message':'Không thể xử lý mẫu. Kiểm tra log tại Pi.'}
    if isinstance(row,Measurement) and row.status=='FAILED' and row.error:
        result['error']='Lượt đo lỗi. Kiểm tra log phiên tại Pi.'
    for key in ('folder','path','station_slot'):
        if not admin:result.pop(key,None)
    return result


def bad_request(error):raise HTTPException(409,str(error))


@router.get('/persons')
def people(user: User=Depends(current_user),db: Session=Depends(db_session),q:str='',offset:int=0,limit:int=200,paged:bool=False):
    query=select(Person).where(Person.status!='DELETED')
    if user.role!='ADMIN':query=query.where(Person.owner_id==user.id)
    if q.strip():query=query.where(or_(Person.display_name.icontains(q.strip(),autoescape=True),Person.code.icontains(q.strip(),autoescape=True)))
    return page(db,query.order_by(Person.created_at.desc(),Person.id),view,offset,limit,paged)


@router.post('/persons',status_code=201)
def person_create(data:PersonInput,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    if not data.consent or not data.display_name.strip():raise HTTPException(422,'Cần tên và sự đồng ý trước khi đăng ký')
    person=Person(owner_id=user.id,display_name=data.display_name.strip(),code=data.code.strip() or 'P'+uuid.uuid4().hex[:10],consent=True)
    db.add(person)
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'Mã hồ sơ đã tồn tại')
    return view(person)


@router.patch('/persons/{identifier}')
def person_update(identifier:str,data:PersonInput,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    actor_id=user.id
    db.rollback();db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    user=db.get(User,actor_id)
    person=owned(db,Person,identifier,user)
    if person.status=='DELETED':raise HTTPException(409,'Hồ sơ đã xóa')
    if not data.display_name.strip():raise HTTPException(422,'Tên không được trống')
    person.display_name=data.display_name.strip();person.consent=data.consent
    person.status='ACTIVE' if data.consent else 'REVOKED'
    if not data.consent:
        for sample in db.scalars(select(OdorSample).where(OdorSample.reference_person_id==person.id)):
            sample.reference_status='REVOKED';sample.qc={**sample.qc,'ai_ready':False}
    db.commit();return view(person)


@router.delete('/persons/{identifier}')
def person_delete(identifier:str,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    actor_id,actor_role=user.id,user.role
    # Same lock ordering as enrollment creation; serialize reference/AI commits in DB.
    with request.app.state.station.lock:
        db.rollback();db.connection().exec_driver_sql('BEGIN IMMEDIATE')
        person=db.get(Person,identifier)
        if not person or (actor_role!='ADMIN' and person.owner_id!=actor_id):raise HTTPException(404,'Không tìm thấy hồ sơ')
        if person.status=='DELETED':return {'status':'DELETED','id':identifier}
        pending=db.scalar(select(Measurement.id).where(Measurement.person_id==identifier,
            Measurement.status.in_(('CREATED','CAPTURING','FINALIZING','PENDING_SYNC'))))
        if pending:raise HTTPException(409,'Hồ sơ đang có lượt đăng ký. Hãy hoàn tất hoặc hủy lượt trước khi xóa.')
        person.status='DELETED';person.consent=False
        for sample in db.scalars(select(OdorSample).where(OdorSample.reference_person_id==identifier,OdorSample.reference_status=='REGISTERED')):
            sample.reference_status='REVOKED';sample.qc={**sample.qc,'ai_ready':False}
        db.add(SystemLog(actor_id=actor_id,action='PERSON_DELETED',message=json.dumps({'person_id':identifier},ensure_ascii=False)))
        db.commit()
        return {'status':'DELETED','id':identifier}


@router.get('/persons/{identifier}/reference-options')
def reference_options(identifier:str,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session),
                      q:str='',offset:int=0,mode:str='',limit:int=100):
    person=owned(db,Person,identifier,user)
    if person.status=='DELETED':raise HTTPException(404,'Hồ sơ đã xóa')
    mode=mode or {'simulation':'SIMULATED','emulation':'EMULATED','hardware':'HARDWARE'}[request.app.state.settings.mode]
    if mode not in ('SIMULATED','EMULATED','HARDWARE') or offset<0:raise HTTPException(422,'Chế độ hoặc phân trang không hợp lệ')
    base=select(OdorSample).where(OdorSample.owner_id==person.owner_id,OdorSample.mode==mode)
    eligible=base.where(OdorSample.process_status=='COMPLETE',OdorSample.finalized.is_(True),
        or_(OdorSample.reference_person_id.is_(None),OdorSample.reference_person_id==person.id))
    if q.strip():eligible=eligible.where(OdorSample.display_name.icontains(q.strip(),autoescape=True))
    if not 1<=limit<=100:raise HTTPException(422,'Phân trang không hợp lệ')
    listing=page(db,eligible.order_by(OdorSample.created_at.desc(),OdorSample.id),view,offset,limit,True)
    active=db.scalars(base.where(OdorSample.reference_person_id==person.id,OdorSample.reference_status=='REGISTERED'))
    return {**listing,'samples':listing['items'],'active_samples':[view(s) for s in active],'mode':mode}


def replace_reference(db, ai, person, sample_id, actor_id):
    sample=db.get(OdorSample,sample_id)
    if not sample or sample.owner_id!=person.owner_id:raise HTTPException(404,'Không tìm thấy mẫu thuộc tài khoản của hồ sơ')
    if sample.reference_person_id not in (None,person.id):
        raise HTTPException(409,'Mẫu đã gắn với danh tính khác; không thể chuyển sang hồ sơ này')
    if not sample.finalized or sample.process_status!='COMPLETE':
        raise HTTPException(409,'Chỉ chọn mẫu COMPLETE đã chốt file và lưu database')
    duplicate=db.scalar(select(OdorSample.id).where(OdorSample.owner_id==person.owner_id,
        OdorSample.mode==sample.mode,OdorSample.raw_sha256==sample.raw_sha256,
        OdorSample.reference_status=='REGISTERED',OdorSample.reference_person_id!=person.id))
    if duplicate:raise HTTPException(409,'Cùng dữ liệu raw đã được đăng ký cho danh tính khác')
    try:ai.sample_input(db,sample)
    except (OSError,ValueError,KeyError):raise HTTPException(409,'File mẫu không đầy đủ, UUID hoặc hash không khớp; giữ nguyên mẫu để kiểm tra')
    previous=list(db.scalars(select(OdorSample).where(OdorSample.reference_person_id==person.id,
        OdorSample.mode==sample.mode,OdorSample.reference_status=='REGISTERED',OdorSample.id!=sample.id)))
    changed=sample.reference_status!='REGISTERED' or sample.reference_person_id!=person.id or bool(previous)
    for old in previous:
        old.reference_status='REVOKED';old.qc={**old.qc,'ai_ready':False}
    if sample.reference_status!='REGISTERED' or sample.reference_person_id!=person.id:
        sample.qc={k:v for k,v in sample.qc.items() if k not in ('feature_artifact','model_version')}
        sample.qc={**sample.qc,'ai_ready':False}
    sample.reference_status='REGISTERED';sample.reference_person_id=person.id
    if changed:
        db.add(SystemLog(actor_id=actor_id,action='PERSON_REFERENCE_CHANGED',message=json.dumps({
            'person_id':person.id,'sample_id':sample.id,'mode':sample.mode,'raw_sha256':sample.raw_sha256,
            'replaced_sample_ids':[old.id for old in previous]},ensure_ascii=False)))
    return sample, previous, changed


@router.post('/persons/{identifier}/reference')
def select_reference(identifier:str,data:ReferenceSelection,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    actor_id,actor_role=user.id,user.role
    # Serialize competing reference changes, consent changes and AI commits.
    # File/model inference never runs here; only the finalized raw integrity check.
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    try:
        person=db.get(Person,identifier)
        if not person or (actor_role!='ADMIN' and person.owner_id!=actor_id):
            raise HTTPException(404,'Không tìm thấy hồ sơ được phép truy cập')
        if not person.consent or person.status!='ACTIVE':raise HTTPException(409,'Hồ sơ chưa có sự đồng ý còn hiệu lực')
        sample, previous, changed=replace_reference(db,request.app.state.ai,person,data.sample_id,actor_id)
        db.commit()
        return {'sample':view(sample),'replaced_sample_ids':[old.id for old in previous],'changed':changed}
    except Exception:
        db.rollback();raise


@router.get('/persons/{identifier}/reference-l2')
def l2_catalog(identifier:str, request:Request, user:User=Depends(current_user), db:Session=Depends(db_session)):
    person=owned(db,Person,identifier,user)
    if not person.consent or person.status!='ACTIVE':
        raise HTTPException(409,'Hồ sơ chưa có sự đồng ý còn hiệu lực')
    registry=request.app.state.ai.registry
    available=registry.mode=='HARDWARE' and registry.model_info('j3')['status']=='READY'
    sessions=[session for session in j3_profile.catalog(db,person.owner_id)
              if any(p['id']==identifier for p in session['people'])] if available else []
    return {'available':available,'sessions':sessions}


@router.post('/persons/{identifier}/reference-l2')
def l2_preview_or_apply(identifier:str,data:L2Selection,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    ai=request.app.state.ai
    actor_id,actor_role=user.id,user.role
    anchor=owned(db,Person,identifier,user)
    owner=anchor.owner_id
    if (ai.registry.mode!='HARDWARE' or ai.registry.model_info('j3')['status']!='READY'
            or not anchor.consent or anchor.status!='ACTIVE' or identifier not in data.samples):
        raise HTTPException(409,'Chọn hồ sơ hiện tại trong bộ L2 ở chế độ phần cứng')
    scope=[actor_id,identifier,owner,data.session_id]
    try:
        proposal=j3_profile.l2_inputs(db,ai,owner,data.session_id,data.samples)
        banks,entries,by_trial,roster=proposal
        result=ai.registry.worker('j3',{'operation':'suggest','banks':banks})
        if 'selected' not in result:
            raise ValueError(result.get('message','Không thể chạy L2 cho các mẫu đã chọn'))
        selected=[{**entries[by_trial[info['trial_id']]],'Q':info['Q'],'weak':info['weak']}
                  for info in result['selected'].values()]
        token=j3_profile.proposal_digest(proposal,result,scope)
        if data.preview is None:
            current={person_id:db.get(OdorSample,sample_id).display_name for sample_id,person_id,_ in roster}
            selected=[{**item,'current_name':current.get(item['person_id'])} for item in selected]
            return {'selected':[{k:v for k,v in item.items() if k not in ('sha','metadata')} for item in selected],
                    'preview':token,'search':result['selection']}
        if token!=data.preview:
            raise ValueError('Mẫu hoặc cấu hình đã đổi. Hãy tạo đề xuất L2 mới.')
        db.rollback()
        db.connection().exec_driver_sql('BEGIN IMMEDIATE')
        account=db.get(User,actor_id)
        if not account or account.status!='ACTIVE' or account.role!=actor_role:
            raise ValueError('Quyền thao tác đã thay đổi')
        if j3_profile.l2_inputs(db,ai,owner,data.session_id,data.samples)!=proposal:
            raise ValueError('Ứng viên hoặc mẫu đăng ký đã thay đổi')
        changed=[]
        for item in selected:
            person=db.get(Person,item['person_id'])
            if not person or person.owner_id!=owner or not person.consent or person.status!='ACTIVE':
                raise ValueError('Hồ sơ không còn đủ quyền sử dụng')
            sample,_,modified=replace_reference(db,ai,person,item['sample_id'],actor_id)
            if modified:
                changed.append(sample.id)
        db.add(SystemLog(actor_id=actor_id,action='L2_REFERENCES_APPLIED',message=json.dumps(changed)))
        db.commit()
        return {'applied':True,'changed':changed}
    except (ValueError,OSError,KeyError) as error:
        db.rollback()
        message=str(error) if isinstance(error,ValueError) else 'Không đọc được ứng viên L2'
        raise HTTPException(409,message) from error
    except Exception:
        db.rollback()
        raise


@router.post('/measurements',status_code=202)
def measure(data:MeasureInput,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    try:
        existing=db.scalar(select(Measurement).where(Measurement.owner_id==user.id,Measurement.idempotency_key==data.idempotency_key))
        station=request.app.state.station
        with station.lock:
            device_session=station.j3_session()
        selection=(existing.config.get('model_selection') if existing else
                   request.app.state.ai.registry.snapshot(db,user.id,data.purpose,data.model_key,device_session=device_session))
        return view(request.app.state.station.create(user,data.purpose,data.person_id,data.name,data.idempotency_key,selection,data.model_key,j3_candidate=data.j3_candidate))
    except ValueError as e:bad_request(e)


@router.get('/measurements')
def measurements(user:User=Depends(current_user),db:Session=Depends(db_session),offset:int=0,q:str='',status:str='',limit:int=100,paged:bool=False):
    if offset<0:raise HTTPException(422,'Invalid offset')
    query=select(Measurement)
    if user.role!='ADMIN':query=query.where(Measurement.owner_id==user.id)
    if q.strip():query=query.where(or_(Measurement.draft_name.icontains(q.strip(),autoescape=True),Measurement.auto_name.icontains(q.strip(),autoescape=True)))
    if status:query=query.where(Measurement.status==status)
    return page(db,query.order_by(Measurement.created_at.desc(),Measurement.id),view,offset,limit,paged)


@router.get('/measurements/{identifier}')
def measurement(identifier:str,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session),
                history_seconds: Literal['60','120','600']='60'):
    m=owned(db,Measurement,identifier,user)
    sample=db.scalar(select(OdorSample).where(OdorSample.measurement_id==m.id))
    s=request.app.state.station.snapshot(user.role=='ADMIN',int(history_seconds)) if request.app.state.station.active_id==m.id else None
    person=db.get(Person,m.person_id) if m.person_id else None
    task='REFERENCE' if m.purpose=='ENROLLMENT' else m.purpose
    job=db.scalar(select(InferenceResult).where(InferenceResult.sample_id==sample.id,InferenceResult.task==task)
        .order_by(InferenceResult.created_at.desc(),literal_column('inference_results.rowid').desc())) if sample else None
    return {**view(m), 'sample_id':sample.id if sample else None,'person_name':person.display_name if person else None,
        'reference_status':sample.reference_status if sample else None,'j3_candidate':bool(m.config.get('j3_candidate')),'workflow_job':view(job) if job else None,
        'ai_status':(request.app.state.ai.registry.model_info(m.config['model_selection']['model_key'])
                     if m.config.get('model_selection') else request.app.state.ai.adapter.get_model_status(task)),
        'device':s if s and s['active_measurement_id']==m.id else None}


@router.patch('/measurements/{identifier}')
def draft(identifier:str,data:NameInput,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    with request.app.state.station.lock:
        m=owned(db,Measurement,identifier,user)
        if m.status not in ('CREATED','CAPTURING'):raise HTTPException(409,'Lượt đang chốt, đổi tên ở thư viện sau khi lưu')
        m.draft_name=data.display_name.strip();db.commit();return view(m)


@router.post('/measurements/{identifier}/cancel',status_code=202)
def cancel(identifier:str,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    owned(db,Measurement,identifier,user)
    try:request.app.state.station.cancel(identifier)
    except ValueError as e:bad_request(e)
    return {'status':'CANCEL_REQUESTED','message':'Đang hủy lượt; bơm theo vòng đời phiên'}


@router.get('/samples')
def samples(request:Request,user:User=Depends(current_user),db:Session=Depends(db_session),q:str='',status:str='',offset:int=0,
            eligible_for_inference:bool=False,limit:int=100,paged:bool=False):
    if offset<0:raise HTTPException(422,'Invalid offset')
    query=select(OdorSample)
    if user.role!='ADMIN':query=query.where(OdorSample.owner_id==user.id)
    if q.strip():query=query.where(OdorSample.display_name.icontains(q.strip(),autoescape=True))
    if status:query=query.where(OdorSample.reference_status==status)
    if eligible_for_inference:
        mode={'simulation':'SIMULATED','emulation':'EMULATED','hardware':'HARDWARE'}[request.app.state.settings.mode]
        query=query.where(OdorSample.finalized.is_(True),OdorSample.process_status=='COMPLETE',OdorSample.mode==mode)
    return page(db,query.order_by(OdorSample.created_at.desc(),OdorSample.id),lambda s:view(s,user.role=='ADMIN'),offset,limit,paged)


@router.get('/samples/{identifier}')
def sample_detail(identifier:str,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session)):
    s=owned(db,OdorSample,identifier,user)
    mode={'simulation':'SIMULATED','emulation':'EMULATED','hardware':'HARDWARE'}[request.app.state.settings.mode]
    return {**view(s,user.role=='ADMIN'),'eligible_for_inference':s.finalized and s.process_status=='COMPLETE' and s.mode==mode}


@router.get('/samples/{identifier}/eligibility')
def sample_eligibility(identifier:str,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session)):
    s=owned(db,OdorSample,identifier,user)
    mode={'simulation':'SIMULATED','emulation':'EMULATED','hardware':'HARDWARE'}[request.app.state.settings.mode]
    if not s.finalized or s.process_status!='COMPLETE' or s.mode!=mode:raise HTTPException(409,'Mẫu chưa hoàn chỉnh hoặc khác chế độ hiện tại')
    return view(s,user.role=='ADMIN')


@router.patch('/samples/{identifier}')
def rename(identifier:str,data:NameInput,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    s=owned(db,OdorSample,identifier,user)
    if not data.display_name.strip():raise HTTPException(422,'Tên không được trống')
    s.display_name=data.display_name.strip();db.commit();return view(s)


@router.post('/samples/{identifier}/revoke-reference')
def revoke(identifier:str,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    s=owned(db,OdorSample,identifier,user);s.reference_status='REVOKED';s.qc={**s.qc,'ai_ready':False};db.commit();return view(s)


@router.post('/samples/{identifier}/inferences',status_code=202)
def infer(identifier:str,data:InferInput,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    s=owned(db,OdorSample,identifier,user)
    if not s.finalized or s.process_status!='COMPLETE':raise HTTPException(409,'Chỉ chạy AI trên mẫu COMPLETE đã chốt')
    mode={'simulation':'SIMULATED','emulation':'EMULATED','hardware':'HARDWARE'}[request.app.state.settings.mode]
    if data.task in ('IDENTIFICATION','COFFEE') and s.mode!=mode:raise HTTPException(409,'Mẫu khác chế độ hiện tại')
    if data.idempotency_key.startswith('auto:'):raise HTTPException(422,'Idempotency key dành cho hệ thống')
    if data.task=='REFERENCE':
        data.target_person_id=s.reference_person_id
        if not data.target_person_id:raise HTTPException(409,'Mẫu chưa đăng ký cho hồ sơ')
        p=owned(db,Person,data.target_person_id,user)
        if not p.consent:raise HTTPException(409,'Đồng ý sử dụng hồ sơ đã thu hồi')
    elif data.target_person_id:raise HTTPException(422,'Task này không nhận danh tính đích')
    selection=None
    if data.retry_job_id:
        previous=db.get(InferenceResult,data.retry_job_id)
        if not previous or previous.requested_by!=user.id or previous.sample_id!=s.id or previous.task!=data.task or data.model_key:
            raise HTTPException(404,'Không tìm thấy job để thử lại')
        selection=previous.request_config or None
        if data.task in ('IDENTIFICATION','COFFEE'):
            from ..services.registry import MODELS
            if not selection or selection.get('model_key') not in MODELS:
                raise HTTPException(409,'Model cũ chỉ còn trong lịch sử. Hãy tạo lượt phân tích mới.')
    try:return view(request.app.state.ai.submit(user,s,data.task,data.target_person_id,data.idempotency_key,selection,data.model_key))
    except ValueError as e:bad_request(e)


@router.get('/samples/{identifier}/inferences')
def results(identifier:str,user:User=Depends(current_user),db:Session=Depends(db_session)):
    owned(db,OdorSample,identifier,user)
    query=select(InferenceResult).where(InferenceResult.sample_id==identifier)
    if user.role!='ADMIN':query=query.where(InferenceResult.requested_by==user.id)
    return [view(r) for r in db.scalars(query.order_by(InferenceResult.created_at.desc()).limit(100))]


@router.get('/inferences/{identifier}')
def result(identifier:str,user:User=Depends(current_user),db:Session=Depends(db_session)):
    r=db.get(InferenceResult,identifier)
    if not r or (user.role!='ADMIN' and r.requested_by!=user.id):raise HTTPException(404,'Không tìm thấy kết quả')
    return view(r)


@router.post('/device/actions')
def user_session_action(data:UserSessionAction,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    station=request.app.state.station
    with station.lock:
        if data.action=='close' and station.active_id:
            active=db.get(Measurement,station.active_id)
            if user.role!='ADMIN' and (not active or active.owner_id!=user.id):
                raise HTTPException(409,'Tài khoản khác đang đo; không thể tắt phiên của họ')
        try:
            if data.action=='open':station.open()
            else:station.end()
            station.log(data.action+' by '+user.id,'USER_DEVICE_ACTION')
        except (OSError,RuntimeError,ValueError) as e:
            request.app.state.security_audit.record('DEVICE_ACTION_FAILED')
            if station.state=='FAULT' or isinstance(e,(OSError,RuntimeError)):
                raise HTTPException(409,'Thao tác thiết bị thất bại. Kiểm tra trạng thái và log tại Pi.') from e
            bad_request(e)
        return station.snapshot(user.role=='ADMIN')


@router.post('/admin/device/actions',dependencies=[Depends(admin_user)])
def action(data:ActionInput,request:Request,user:User=Depends(csrf_user)):
    station=request.app.state.station
    try:
        if data.action=='open':station.open()
        elif data.action=='close':station.end()
        elif data.action=='fault':station.gateway.simulate_fault()
        else:station.clean(data.seconds,user)
        station.log(data.action+' by '+user.id,'ADMIN_DEVICE_ACTION')
    except (OSError,RuntimeError,ValueError) as e:
        request.app.state.security_audit.record('DEVICE_ACTION_FAILED')
        if station.state=='FAULT' or isinstance(e,(OSError,RuntimeError)):
            raise HTTPException(409,'Thao tác thiết bị thất bại. Kiểm tra trạng thái và log tại Pi.') from e
        bad_request(e)
    return station.snapshot(True)


@router.get('/admin/settings',dependencies=[Depends(admin_user)])
def get_config(request:Request):return request.app.state.station.config


@router.patch('/admin/settings',dependencies=[Depends(admin_user)])
def set_config(data:TimingInput,request:Request,user:User=Depends(csrf_user)):
    try:request.app.state.station.configure(data.model_dump())
    except (OSError,ValueError,RuntimeError) as e:
        if isinstance(e,ValueError):bad_request(e)
        raise HTTPException(409,'Không thể áp dụng cấu hình thiết bị') from e
    request.app.state.security_audit.record('STATION_CONFIG_UPDATED',user.id)
    return request.app.state.station.config


@router.get('/admin/backups',dependencies=[Depends(admin_user)])
def backups(request:Request):
    return [{'id':p.stem,'bytes':p.stat().st_size} for p in sorted(request.app.state.settings.backup_root.glob('*.zip'),reverse=True)]


@router.post('/admin/backups',dependencies=[Depends(admin_user)])
def backup(request:Request,user:User=Depends(csrf_user)):
    station=request.app.state.station
    with station.lock:
        if station.active_id or station.state!='OFFLINE':raise HTTPException(409,'Kết thúc phiên vận hành trước khi backup')
        try:path=create_backup(request.app.state.settings)
        except (ValueError,OSError) as e:raise HTTPException(409,'Không thể tạo bản sao dữ liệu') from e
        station.log('backup '+path.name,'BACKUP')
    return {'id':path.stem,'bytes':path.stat().st_size}


def backup_path(settings,identifier):
    if not all(c.isalnum() or c in '_-' for c in identifier):raise HTTPException(404,'Invalid backup ID')
    path=settings.backup_root/(identifier+'.zip')
    if path.is_symlink() or not path.is_file():raise HTTPException(404,'Backup không tồn tại')
    return path


@router.get('/admin/backups/{identifier}',dependencies=[Depends(admin_user)])
def download_backup(identifier:str,request:Request):
    path=backup_path(request.app.state.settings,identifier)
    request.app.state.security_audit.record('BACKUP_DOWNLOADED')
    return FileResponse(path,filename=path.name,media_type='application/zip')


@router.post('/admin/backups/{identifier}/restore',dependencies=[Depends(admin_user)])
def restore(identifier:str,request:Request,user:User=Depends(csrf_user)):
    settings=request.app.state.settings
    dest=settings.backup_root.parent/'restores'/uuid.uuid4().hex
    try:config=restore_backup(backup_path(settings,identifier),dest)
    except (ValueError,OSError,BadZipFile,KeyError) as e:
        raise HTTPException(409,'Không thể khôi phục bản sao. Kiểm tra định dạng và tính toàn vẹn.') from e
    request.app.state.security_audit.record('BACKUP_RESTORED',user.id)
    return {'config_path':str(config),'message':'Đã khôi phục vào vùng mới; DB đang chạy không bị thay thế. Tắt server trước khi dùng cấu hình này.'}


@router.get('/admin/samples/{identifier}/export',dependencies=[Depends(admin_user)])
def export(identifier:str,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session)):
    sample=owned(db,OdorSample,identifier,user)
    try:query=request.app.state.ai.sample_input(db,sample)
    except (ValueError,OSError,KeyError) as e:
        raise HTTPException(409,'Không thể xuất mẫu. Kiểm tra dữ liệu đã chốt.') from e
    request.app.state.security_audit.record('SAMPLE_EXPORTED')
    return FileResponse(query['raw_path'],filename=sample.id+'.csv',media_type='text/csv')
