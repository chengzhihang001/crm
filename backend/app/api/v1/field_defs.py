# -*- coding: utf-8 -*-
"""字段管理接口：字段定义查看、新增自定义字段、修改、启停。

权限：仅管理员（is_superuser=1）可管理字段定义。
规范：编码不可改；系统字段不可改类型、不可停用；字段只能软停用，数据保留。
"""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token, oauth2_scheme
from app.models.case import FieldDef
from app.models.operation_log import OperationLog
from app.models.user import User

router = APIRouter()

ALLOWED_TYPES = {'text', 'textarea', 'number', 'date', 'select', 'multiselect', 'user'}


def get_current_admin(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    """获取当前超级管理员用户；非超管返回 403，禁用账号返回 403。"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的令牌")
    user = db.query(User).filter(User.id == int(payload.get("sub")), User.is_deleted == 0).first()
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在")
    if user.status != 1:
        raise HTTPException(status_code=403, detail="用户已被禁用")
    if not user.is_superuser:
        raise HTTPException(status_code=403, detail="仅管理员可管理字段结构")
    return user


def field_dict(f: FieldDef) -> dict:
    return {
        "id": f.id, "entity": f.entity, "code": f.code, "label": f.label,
        "field_type": f.field_type, "options": f.options or [],
        "default_value": f.default_value, "is_required": f.is_required,
        "is_system": f.is_system, "is_computed": f.is_computed,
        "sort_order": f.sort_order, "visible_roles": f.visible_roles or '',
        "editable_roles": f.editable_roles or '', "help_text": f.help_text or '',
        "status": f.status,
        "created_at": f.created_at.strftime('%Y-%m-%d %H:%M:%S') if f.created_at else '',
        "updated_at": f.updated_at.strftime('%Y-%m-%d %H:%M:%S') if f.updated_at else '',
    }


def _log(db: Session, user: User, action: str, desc: str):
    db.add(OperationLog(user_id=user.id, username=user.username, operation_type=action,
                        module='field_defs', description=desc[:490], status='success'))


@router.get("/defs", response_model=dict)
async def list_field_defs(entity: str = Query('case'), include_disabled: bool = Query(True),
                          db: Session = Depends(get_db),
                          token: str = Depends(oauth2_scheme)):
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="无效的令牌")
    q = db.query(FieldDef).filter(FieldDef.entity == entity)
    if not include_disabled:
        q = q.filter(FieldDef.status == 1)
    rows = q.order_by(FieldDef.sort_order, FieldDef.id).all()
    return {"code": 200, "message": "查询成功", "data": [field_dict(f) for f in rows]}


class FieldCreateBody(BaseModel):
    label: str
    field_type: str = 'text'
    options: Optional[List[str]] = None
    default_value: Optional[str] = None
    is_required: int = 0
    help_text: Optional[str] = None
    sort_order: Optional[int] = None
    entity: str = 'case'


@router.post("/defs", response_model=dict)
async def create_field_def(body: FieldCreateBody, db: Session = Depends(get_db),
                           admin: User = Depends(get_current_admin)):
    label = (body.label or '').strip()
    if not label:
        raise HTTPException(status_code=400, detail="字段名称不能为空")
    if body.field_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="不支持的字段类型：%s" % body.field_type)
    if db.query(FieldDef).filter(FieldDef.entity == body.entity,
                                 FieldDef.label == label).first():
        raise HTTPException(status_code=400, detail="同名字段已存在：%s" % label)
    code = 'cf_' + uuid.uuid4().hex[:8]
    max_order = db.query(FieldDef).filter(FieldDef.entity == body.entity).count()
    f = FieldDef(entity=body.entity, code=code, label=label, field_type=body.field_type,
                 options=body.options or None, default_value=body.default_value,
                 is_required=body.is_required, is_system=0, is_computed=0,
                 sort_order=body.sort_order if body.sort_order is not None else max_order,
                 help_text=body.help_text, status=1, created_by=admin.id, updated_by=admin.id)
    db.add(f)
    _log(db, admin, 'CREATE', '新增自定义字段：%s（%s / %s）' % (label, code, body.field_type))
    db.commit()
    db.refresh(f)
    return {"code": 200, "message": "字段已新增", "data": field_dict(f)}


class FieldUpdateBody(BaseModel):
    label: Optional[str] = None
    field_type: Optional[str] = None
    options: Optional[List[str]] = None
    default_value: Optional[str] = None
    is_required: Optional[int] = None
    help_text: Optional[str] = None
    sort_order: Optional[int] = None
    visible_roles: Optional[str] = None
    editable_roles: Optional[str] = None


@router.put("/defs/{field_id}", response_model=dict)
async def update_field_def(field_id: int, body: FieldUpdateBody, db: Session = Depends(get_db),
                           admin: User = Depends(get_current_admin)):
    f = db.query(FieldDef).filter(FieldDef.id == field_id).first()
    if not f:
        raise HTTPException(status_code=404, detail="字段不存在")
    data = body.dict(exclude_unset=True)
    if 'label' in data and not (data['label'] or '').strip():
        raise HTTPException(status_code=400, detail="字段名称不能为空")
    if 'field_type' in data:
        if f.is_system and data['field_type'] != f.field_type:
            raise HTTPException(status_code=400, detail="系统字段不可修改类型")
        if not f.is_system and data['field_type'] not in ALLOWED_TYPES:
            raise HTTPException(status_code=400, detail="不支持的字段类型")
    before = '%s/%s' % (f.label, f.field_type)
    for k, v in data.items():
        setattr(f, k, v)
    f.updated_by = admin.id
    _log(db, admin, 'UPDATE', '修改字段：%s → %s' % (before, '%s/%s' % (f.label, f.field_type)))
    db.commit()
    db.refresh(f)
    return {"code": 200, "message": "更新成功", "data": field_dict(f)}


class FieldStatusBody(BaseModel):
    status: int


@router.post("/defs/{field_id}/status", response_model=dict)
async def set_field_status(field_id: int, body: FieldStatusBody, db: Session = Depends(get_db),
                           admin: User = Depends(get_current_admin)):
    f = db.query(FieldDef).filter(FieldDef.id == field_id).first()
    if not f:
        raise HTTPException(status_code=404, detail="字段不存在")
    if f.is_system and body.status == 0:
        raise HTTPException(status_code=400, detail="系统字段不可停用")
    if body.status not in (0, 1):
        raise HTTPException(status_code=400, detail="状态只能是 1（启用）或 0（停用）")
    f.status = body.status
    f.updated_by = admin.id
    _log(db, admin, 'UPDATE', '%s字段：%s（%s）' % ('启用' if body.status else '停用', f.label, f.code))
    db.commit()
    db.refresh(f)
    return {"code": 200, "message": "已启用" if body.status else "已停用", "data": field_dict(f)}
