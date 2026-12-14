# -*- coding: utf-8 -*-
"""案件进度接口：列表、详情、改字段、跟进记录。"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.case_fields import CASE_FIELD_SEED
from app.core.database import get_db
from app.core.security import decode_token, oauth2_scheme
from app.models.case import Case, CaseNote, FieldDef
from app.models.operation_log import OperationLog
from app.models.user import User

router = APIRouter()

# 可直接写 cases 列的字段（不含计算字段与 extra）
STORED_FIELDS = {c[0] for c in CASE_FIELD_SEED} - {'service_days', 'extra'}
NUMERIC_FIELDS = {'debt_amount', 'repaid_amount'}
INT_FIELDS = {'collection_count'}


def get_current_user_id(token: str = Depends(oauth2_scheme)) -> int:
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的令牌")
    return int(payload.get("sub"))


def _json_value(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    return v


def case_dict(c: Case) -> dict:
    data = {f: _json_value(getattr(c, f)) for f in sorted(STORED_FIELDS)}
    data.update({
        "id": c.id,
        "source_sheet": c.source_sheet,
        "source_row": c.source_row,
        "extra": c.extra or {},
        "created_at": c.created_at.strftime('%Y-%m-%d %H:%M:%S') if c.created_at else '',
        "updated_at": c.updated_at.strftime('%Y-%m-%d %H:%M:%S') if c.updated_at else '',
    })
    return data


def note_dict(n: CaseNote) -> dict:
    return {
        "id": n.id, "case_id": n.case_id, "note_date": n.note_date, "author": n.author,
        "client": n.client, "debtor": n.debtor, "case_no": n.case_no, "content": n.content,
        "created_at": n.created_at.strftime('%Y-%m-%d %H:%M:%S') if n.created_at else '',
    }


def _get_case_or_404(db: Session, case_id: int) -> Case:
    c = db.query(Case).filter(Case.id == case_id, Case.is_deleted == 0).first()
    if not c:
        raise HTTPException(status_code=404, detail="案件不存在")
    return c


@router.get("", response_model=dict)
async def list_cases(
    keyword: Optional[str] = Query(None, description="模糊搜索：客户/债务人/案件号/法院"),
    source_sheet: Optional[str] = Query(None, description="来源表：主表/待完结/完结表/律所三方"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """案件列表（分页）"""
    query = db.query(Case).filter(Case.is_deleted == 0)
    if source_sheet:
        query = query.filter(Case.source_sheet == source_sheet)
    if keyword:
        like = '%%%s%%' % keyword
        query = query.filter(or_(Case.customer_name.like(like), Case.debtor_name.like(like),
                                 Case.case_no.like(like), Case.court.like(like)))
    total = query.count()
    rows = (query.order_by(Case.source_sheet, Case.source_row)
            .offset((page - 1) * page_size).limit(page_size).all())
    return {
        "code": 200, "message": "查询成功",
        "data": {
            "items": [case_dict(c) for c in rows],
            "total": total, "page": page, "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
        },
    }


@router.get("/{case_id}", response_model=dict)
async def get_case(case_id: int, db: Session = Depends(get_db),
                   current_user_id: int = Depends(get_current_user_id)):
    """案件详情（含跟进记录）"""
    c = _get_case_or_404(db, case_id)
    notes = (db.query(CaseNote).filter(CaseNote.case_id == case_id, CaseNote.is_deleted == 0)
             .order_by(CaseNote.id.desc()).all())
    data = case_dict(c)
    data["notes"] = [note_dict(n) for n in notes]
    return {"code": 200, "message": "查询成功", "data": data}


class CaseUpdateBody(BaseModel):
    values: dict


@router.put("/{case_id}", response_model=dict)
async def update_case(case_id: int, body: CaseUpdateBody, db: Session = Depends(get_db),
                      current_user_id: int = Depends(get_current_user_id)):
    """修改案件字段：系统字段写列，自定义字段写 extra"""
    c = _get_case_or_404(db, case_id)
    custom_codes = {code for (code,) in db.query(FieldDef.code).filter(
        FieldDef.entity == 'case', FieldDef.is_system == 0).all()}
    changed = []
    extra = dict(c.extra or {})
    for key, val in (body.values or {}).items():
        if key in STORED_FIELDS:
            if key in NUMERIC_FIELDS:
                if val in (None, ''):
                    val = None
                else:
                    try:
                        val = Decimal(str(val))
                    except InvalidOperation:
                        raise HTTPException(status_code=400, detail="%s 需要数值" % key)
            elif key in INT_FIELDS:
                if val in (None, ''):
                    val = None
                else:
                    try:
                        val = int(val)
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=400, detail="%s 需要整数" % key)
            elif val is None:
                val = ''
            setattr(c, key, val)
            changed.append(key)
        elif key in custom_codes:
            if val in (None, ''):
                extra.pop(key, None)
            else:
                extra[key] = val
            changed.append(key)
        else:
            raise HTTPException(status_code=400, detail="未知字段：%s" % key)
    c.extra = extra
    c.updated_by = current_user_id
    user = db.query(User).filter(User.id == current_user_id).first()
    db.add(OperationLog(user_id=current_user_id, username=user.username if user else None,
                        operation_type='UPDATE', module='cases',
                        description='修改案件 #%s（%s）字段：%s' % (
                            case_id, c.customer_name or '', ','.join(changed)),
                        request_method='PUT', status='success'))
    db.commit()
    db.refresh(c)
    return {"code": 200, "message": "更新成功", "data": case_dict(c)}


class NoteBody(BaseModel):
    content: str
    note_date: Optional[str] = ""


@router.post("/{case_id}/notes", response_model=dict)
async def add_note(case_id: int, body: NoteBody, db: Session = Depends(get_db),
                   current_user_id: int = Depends(get_current_user_id)):
    """新增跟进记录"""
    c = _get_case_or_404(db, case_id)
    content = (body.content or '').strip()
    if not content:
        raise HTTPException(status_code=400, detail="跟进内容不能为空")
    user = db.query(User).filter(User.id == current_user_id).first()
    note = CaseNote(case_id=case_id, content=content,
                    note_date=(body.note_date or '').strip() or datetime.now().strftime('%Y-%m-%d'),
                    author=(user.real_name or user.username) if user else '',
                    client=c.customer_name, debtor=c.debtor_name, case_no=c.case_no,
                    created_by=current_user_id)
    db.add(note)
    db.add(OperationLog(user_id=current_user_id, username=user.username if user else None,
                        operation_type='CREATE', module='case_notes',
                        description='新增案件 #%s 跟进记录' % case_id,
                        request_method='POST', status='success'))
    db.commit()
    db.refresh(note)
    return {"code": 200, "message": "添加成功", "data": note_dict(note)}


@router.get("/{case_id}/notes", response_model=dict)
async def list_notes(case_id: int, db: Session = Depends(get_db),
                     current_user_id: int = Depends(get_current_user_id)):
    _get_case_or_404(db, case_id)
    notes = (db.query(CaseNote).filter(CaseNote.case_id == case_id, CaseNote.is_deleted == 0)
             .order_by(CaseNote.id.desc()).all())
    return {"code": 200, "message": "查询成功", "data": [note_dict(n) for n in notes]}
