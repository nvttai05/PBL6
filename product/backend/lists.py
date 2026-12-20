"""Opt-in pagination keeps legacy array APIs intact."""
from fastapi import HTTPException
from sqlalchemy import select, func


def page(db, query, serialize, offset=0, limit=100, paged=False):
    if offset<0 or not 1<=limit<=200:raise HTTPException(422,'Phân trang không hợp lệ')
    if not paged:return [serialize(row) for row in db.scalars(query.offset(offset).limit(limit))]
    total=db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    items=[serialize(row) for row in db.scalars(query.offset(offset).limit(limit))]
    return {'items':items,'total':total,'offset':offset,'limit':limit,'has_more':offset+len(items)<total}
