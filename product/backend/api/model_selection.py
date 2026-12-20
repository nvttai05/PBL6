"""Model choices for Product and the Admin identification default."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from pydantic import Field
from sqlalchemy import select

from ..models import Setting, SystemLog, User
from ..schemas import StrictInput
from ..security import admin_user, csrf_user, current_user, db_session
from ..services.registry import MODELS
from ..services import j3_profile

router=APIRouter(prefix='/api/v1')


class Policy(StrictInput):
    task: Literal['IDENTIFICATION']
    default: Literal['gallery','f2']


@router.get('/models/options')
def options(task: str,request: Request,user: User=Depends(current_user),db: Session=Depends(db_session)):
    if task not in ('IDENTIFICATION','COFFEE'):
        raise HTTPException(422,'Tác vụ không hỗ trợ chọn model')
    choices=request.app.state.ai.registry.choices(db,task,user.id)
    if task=='IDENTIFICATION':
        option=next((x for x in choices['options'] if x['key']=='j3'),None)
        if option and option['ready']:
            station=request.app.state.station
            with station.lock:
                session_id=station.j3_session()
            profile=j3_profile.current(db,user.id)
            option['ready_new']=bool(profile and session_id==profile['device_session'])
    return choices


@router.get('/admin/model-policy',dependencies=[Depends(admin_user)])
def policy(request: Request,db: Session=Depends(db_session)):
    registry=request.app.state.ai.registry
    return {'policy':registry.policy(db),'models':[
        {'key':key,'task':task,'label':label,'status':registry.model_info(key)['status']}
        for key,(task,label,*_) in MODELS.items()]}


@router.post('/admin/model-policy',dependencies=[Depends(admin_user)])
def update(policy: Policy,request: Request,user: User=Depends(csrf_user),db: Session=Depends(db_session)):
    registry=request.app.state.ai.registry
    if registry.model_info(policy.default)['status']!='READY':
        raise HTTPException(422,'Chọn model nhận diện đang sẵn sàng')
    data=registry.policy(db)
    data['IDENTIFICATION']['default']=policy.default
    db.merge(Setting(key='product_model_policy',value=json.dumps(data)))
    db.add(SystemLog(actor_id=user.id,action='MODEL_POLICY_UPDATED',message=policy.task))
    db.commit()
    return data


class J3Approval(StrictInput):
    owner_id: str = Field(min_length=1,max_length=36)
    samples: dict[str, list[str]]


@router.get('/admin/j3',dependencies=[Depends(admin_user)])
def j3_status(request: Request, user: User=Depends(current_user), db: Session=Depends(db_session),owner_id: str=''):
    owner=owner_id or user.id
    users=list(db.scalars(select(User).where(User.status=='ACTIVE').order_by(User.display_name)))
    if not any(u.id==owner for u in users):
        raise HTTPException(404,'Không tìm thấy chủ thư viện')
    station=request.app.state.station
    with station.lock:
        sid=station.j3_session()
    cohort=j3_profile.people(db,owner)
    groups=j3_profile.candidates(db,owner,sid,cohort) if sid and len(cohort)==3 else {}
    profile=j3_profile.current(db,owner)
    try:
        approved=j3_profile.check(db,owner,profile['id']) if profile else None
    except ValueError:
        approved=None
    return {'owners':[{'id':u.id,'label':u.display_name} for u in users], 'owner':owner,'session_open':bool(sid),
            'available':request.app.state.ai.registry.model_info('j3')['status']=='READY',
            'people':[{'id':p.id,'name':p.display_name,'samples':groups.get(p.id,[])} for p in cohort],
            'approved':approved['selected'] if approved else {},
            'approved_current':bool(approved and approved['device_session']==sid)}


@router.post('/admin/j3',dependencies=[Depends(admin_user)])
def j3_approve(data:J3Approval,request:Request,user:User=Depends(csrf_user),db:Session=Depends(db_session)):
    station,ai=request.app.state.station,request.app.state.ai
    with station.lock:
        sid=station.j3_session()
    if not sid or ai.registry.model_info('j3')['status']!='READY':
        raise HTTPException(409,'Mở phiên phần cứng và kiểm tra trạng thái model J3')
    try:
        actor=user.id
        profile=j3_profile.enrollment(db,ai,data.owner_id,sid,data.samples)
        db.rollback()
        with station.lock:
            if station.j3_session()!=sid:
                raise ValueError('Phiên thiết bị đã thay đổi trong lúc duyệt')
            db.connection().exec_driver_sql('BEGIN IMMEDIATE')
            db.merge(Setting(key=j3_profile.profile_key(data.owner_id),value=json.dumps(profile,allow_nan=False)))
            db.flush()
            j3_profile.check(db,data.owner_id,profile['id'])
            j3_profile.validate_inputs(db,ai,profile)
            db.add(SystemLog(actor_id=actor,action='J3_PROFILE_APPROVED',message=profile['id']))
            db.commit()
        return {'selected':profile['selected']}
    except (ValueError,OSError,KeyError) as error:
        db.rollback()
        message=str(error) if not isinstance(error,(OSError,KeyError)) else 'Không đọc được dữ liệu ứng viên J3'
        raise HTTPException(409,message) from error
