"""Model choices for Product and the Admin identification default."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..models import Setting, SystemLog, User
from ..schemas import StrictInput
from ..security import admin_user, csrf_user, current_user, db_session
from ..services.registry import MODELS

router=APIRouter(prefix='/api/v1')


class Policy(StrictInput):
    task: Literal['IDENTIFICATION']
    default: Literal['gallery','f2']


@router.get('/models/options')
def options(task: str,request: Request,user: User=Depends(current_user),db: Session=Depends(db_session)):
    if task not in ('IDENTIFICATION','COFFEE'):
        raise HTTPException(422,'Tác vụ không hỗ trợ chọn model')
    station=request.app.state.station
    with station.lock:
        session_id=station.j3_session()
    return request.app.state.ai.registry.choices(db,task,user.id,session_id)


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
