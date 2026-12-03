import hashlib
import json
from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import DeviceSession, InferenceResult, Measurement, OdorSample, Person, User
from ..schemas import StrictInput
from ..security import admin_user, csrf_user, current_user, db_session
from ..services.backup import create_backup, restore_backup

router=APIRouter(prefix='/api/v1')


class PersonInput(StrictInput):
    display_name: str = Field(min_length=1,max_length=100)
    consent: bool
    code: str = Field(default='',max_length=50)


class MeasureInput(StrictInput):
    purpose: str = Field(pattern='^(ENROLLMENT|VERIFICATION|IDENTIFICATION|COFFEE)$')
    person_id: str | None = None
    name: str = Field(default='',max_length=100)
    idempotency_key: str = Field(min_length=8,max_length=100)


class NameInput(StrictInput):
    display_name: str = Field(max_length=100)


class ActionInput(StrictInput):
    action: str = Field(pattern='^(open|close|clean|fault)$')
    seconds: int = Field(default=60,ge=1,le=3600)


class TimingInput(StrictInput):
    baseline_s: int = Field(ge=1,le=3600)
    wait_prepare_s: int = Field(ge=1,le=3600)
    wait_stabilize_s: int = Field(ge=1,le=3600)
    exposure_s: int = Field(ge=1,le=3600)
    recovery_s: int = Field(ge=1,le=3600)


class InferInput(StrictInput):
    task: str = Field(pattern='^(REFERENCE|VERIFICATION|IDENTIFICATION|COFFEE)$')
    target_person_id: str | None = None
    idempotency_key: str = Field(min_length=8,max_length=100)


def owned(db,cls,identifier,user):
    row=db.get(cls,identifier)
    if not row or (user.role!='ADMIN' and row.owner_id!=user.id):raise HTTPException(404,'Không tìm thấy dữ liệu được phép truy cập')
    return row


def view(row,admin=False):
    result={c.name:getattr(row,c.name) for c in row.__table__.columns}
    for key in ('folder','path','station_slot'):
        if not admin:result.pop(key,None)
    return result


def bad_request(error):raise HTTPException(409,str(error))


@router.get('/persons')
def people(user: User=Depends(current_user),db: Session=Depends(db_session)):
    query=select(Person)
    if user.role!='ADMIN':query=query.where(Person.owner_id==user.id)
    return [view(p) for p in db.scalars(query.order_by(Person.created_at.desc()).limit(200))]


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
    person=owned(db,Person,identifier,user)
    if not data.display_name.strip():raise HTTPException(422,'Tên không được trống')
    person.display_name=data.display_name.strip();person.consent=data.consent
    person.status='ACTIVE' if data.consent else 'REVOKED'
    if not data.consent:
        for sample in db.scalars(select(OdorSample).where(OdorSample.reference_person_id==person.id)):
            sample.reference_status='REVOKED';sample.qc={**sample.qc,'ai_ready':False}
    db.commit();return view(person)


@router.post('/measurements',status_code=202)
def measure(data:MeasureInput,request:Request,user:User=Depends(csrf_user)):
    try:return view(request.app.state.station.create(user,data.purpose,data.person_id,data.name,data.idempotency_key))
    except ValueError as e:bad_request(e)


@router.get('/measurements')
def measurements(user:User=Depends(current_user),db:Session=Depends(db_session),offset:int=0):
    if offset<0:raise HTTPException(422,'Invalid offset')
    q=select(Measurement)
    if user.role!='ADMIN':q=q.where(Measurement.owner_id==user.id)
    return [view(m) for m in db.scalars(q.order_by(Measurement.created_at.desc(),Measurement.id).offset(offset).limit(100))]


@router.get('/measurements/{identifier}')
def measurement(identifier:str,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session)):
    m=owned(db,Measurement,identifier,user)
    sample=db.scalar(select(OdorSample).where(OdorSample.measurement_id==m.id))
    s=request.app.state.station.snapshot(user.role=='ADMIN')
    return {**view(m), 'sample_id':sample.id if sample else None,'device':s if s['active_measurement_id']==m.id else None}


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
def samples(user:User=Depends(current_user),db:Session=Depends(db_session),q:str='',status:str='',offset:int=0):
    if offset<0:raise HTTPException(422,'Invalid offset')
    query=select(OdorSample)
    if user.role!='ADMIN':query=query.where(OdorSample.owner_id==user.id)
    if q:query=query.where(OdorSample.display_name.contains(q,autoescape=True))
    if status:query=query.where(OdorSample.reference_status==status)
    return [view(s,user.role=='ADMIN') for s in db.scalars(query.order_by(OdorSample.created_at.desc(),OdorSample.id).offset(offset).limit(100))]


@router.get('/samples/{identifier}')
def sample_detail(identifier:str,user:User=Depends(current_user),db:Session=Depends(db_session)):
    return view(owned(db,OdorSample,identifier,user),user.role=='ADMIN')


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
    if data.task in ('VERIFICATION','REFERENCE'):
        p=owned(db,Person,data.target_person_id,user)
        if not p.consent:raise HTTPException(409,'Đồng ý sử dụng hồ sơ đã thu hồi')
    elif data.target_person_id:raise HTTPException(422,'Task này không nhận danh tính đích')
    try:return view(request.app.state.ai.submit(user,s,data.task,data.target_person_id,data.idempotency_key))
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


@router.post('/admin/device/actions',dependencies=[Depends(admin_user)])
def action(data:ActionInput,request:Request,user:User=Depends(csrf_user)):
    station=request.app.state.station
    try:
        if data.action=='open':station.open()
        elif data.action=='close':station.end()
        elif data.action=='fault':station.gateway.simulate_fault()
        else:station.clean(data.seconds,user)
        station.log(data.action+' by '+user.id,'ADMIN_DEVICE_ACTION')
    except (ValueError,RuntimeError,TimeoutError) as e:bad_request(e)
    return station.snapshot(True)


@router.get('/admin/settings',dependencies=[Depends(admin_user)])
def get_config(request:Request):return request.app.state.station.config


@router.patch('/admin/settings',dependencies=[Depends(admin_user)])
def set_config(data:TimingInput,request:Request,user:User=Depends(csrf_user)):
    try:request.app.state.station.configure(data.model_dump())
    except (ValueError,RuntimeError) as e:bad_request(e)
    return request.app.state.station.config


@router.get('/admin/backups',dependencies=[Depends(admin_user)])
def backups(request:Request):
    return [{'id':p.stem,'bytes':p.stat().st_size} for p in sorted(request.app.state.settings.backup_root.glob('*.zip'),reverse=True)]


@router.post('/admin/backups',dependencies=[Depends(admin_user)])
def backup(request:Request,user:User=Depends(csrf_user)):
    station=request.app.state.station
    with station.lock:
        if station.active_id or station.state!='OFFLINE':raise HTTPException(409,'Kết thúc phiên vận hành trước khi backup')
        path=create_backup(request.app.state.settings);station.log('backup '+path.name,'BACKUP')
    return {'id':path.stem,'bytes':path.stat().st_size}


def backup_path(settings,identifier):
    if not all(c.isalnum() or c in '_-' for c in identifier):raise HTTPException(404,'Invalid backup ID')
    path=settings.backup_root/(identifier+'.zip')
    if not path.is_file():raise HTTPException(404,'Backup không tồn tại')
    return path


@router.get('/admin/backups/{identifier}',dependencies=[Depends(admin_user)])
def download_backup(identifier:str,request:Request):
    path=backup_path(request.app.state.settings,identifier)
    return FileResponse(path,filename=path.name,media_type='application/zip')


@router.post('/admin/backups/{identifier}/restore',dependencies=[Depends(admin_user)])
def restore(identifier:str,request:Request,user:User=Depends(csrf_user)):
    settings=request.app.state.settings
    dest=settings.backup_root.parent/'restores'/uuid.uuid4().hex
    try:config=restore_backup(backup_path(settings,identifier),dest)
    except ValueError as e:bad_request(e)
    return {'config_path':str(config),'message':'Đã khôi phục vào vùng mới; DB đang chạy không bị thay thế. Tắt server trước khi dùng cấu hình này.'}


@router.get('/admin/samples/{identifier}/export',dependencies=[Depends(admin_user)])
def export(identifier:str,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session)):
    sample=owned(db,OdorSample,identifier,user)
    try:query=request.app.state.ai.sample_input(db,sample)
    except (ValueError,OSError) as e:raise HTTPException(409,str(e))
    return FileResponse(query['raw_path'],filename=sample.id+'.csv',media_type='text/csv')
