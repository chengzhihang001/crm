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
from app.models.customer import Customer
from app.models.service import Service
from app.api.common import scope_user_ids, check_scope_by_uid, log_change
from app.services import date_normalize

router = APIRouter()

# 可直接写 cases 列的字段（不含计算字段与 extra）
STORED_FIELDS = {c[0] for c in CASE_FIELD_SEED} - {'service_days', 'extra'}
NUMERIC_FIELDS = {'debt_amount', 'repaid_amount'}
INT_FIELDS = {'collection_count'}
# 案件字段编码 → 中文名称映射（用于审计日志展示）
CASE_FIELD_LABELS = {c[0]: c[1] for c in CASE_FIELD_SEED}
# 乐观并发控制允许的时间容差（秒）
SYNC_TIME_TOLERANCE_SECONDS = 2.0


from app.api.common import get_active_uid as get_current_user_id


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
        "customer_id": c.customer_id,
        "service_id": c.service_id,
        "contract_id": c.contract_id,
        "court_id": c.court_id,
        "legal_entity_id": c.legal_entity_id,
        "created_at": c.created_at.strftime('%Y-%m-%d %H:%M:%S') if c.created_at else '',
        "updated_at": c.updated_at.isoformat() if c.updated_at else '',
    })
    return data


def note_dict(n: CaseNote) -> dict:
    return {
        "id": n.id, "case_id": n.case_id, "note_date": n.note_date, "author": n.author,
        "client": n.client, "debtor": n.debtor, "case_no": n.case_no, "content": n.content,
        "is_valid": n.is_valid, "invalid_reason": n.invalid_reason,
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
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id),
):
    """案件列表（分页）"""
    query = db.query(Case).filter(Case.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
            svc_ids = db.query(Service.id).filter(Service.owner_id.in_(ids))
            query = query.filter(or_(Case.customer_id.in_(cust_ids),
                                     Case.service_id.in_(svc_ids),
                                     Case.created_by.in_(ids)))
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


# ---------------- 工作台同步接口（按来源表 + 原行号定位，供日志自动化系统切库） ----------------

SOURCE_SHEETS = ('主表', '待完结', '完结表', '律所三方')


class SyncPushBody(BaseModel):
    sheet: Optional[str] = None
    row: Optional[int] = None
    values: dict
    case_id: Optional[int] = None
    base_updated_at: Optional[str] = None


class SyncNoteBody(BaseModel):
    sheet: str
    row: int
    content: str
    note_date: Optional[str] = ""
    author: Optional[str] = ""


class SyncColorBody(BaseModel):
    sheet: str
    row: int
    color: Optional[str] = ""


def _get_case_scoped(db: Session, case_id: int, uid: int) -> Case:
    c = _get_case_or_404(db, case_id)
    check_scope_by_uid(db, uid, 'case', c, '案件')
    return c


def _get_case_by_source(db: Session, sheet: str, row: int) -> Case:
    sheet = (sheet or '').strip()
    if sheet not in SOURCE_SHEETS:
        raise HTTPException(status_code=400, detail="未知来源表：%s" % sheet)
    c = (db.query(Case)
         .filter(Case.source_sheet == sheet, Case.source_row == row, Case.is_deleted == 0)
         .first())
    if not c:
        raise HTTPException(status_code=404, detail="未找到来源表 %s 第 %s 行的案件" % (sheet, row))
    return c


def _cell_str(v: Any) -> str:
    """数据库值 → 表格单元格文本（与原表写法保持一致：金额不带尾零）。"""
    if v is None:
        return ''
    if isinstance(v, Decimal):
        return format(v.normalize(), 'f')
    return str(v)


def _apply_case_values(db: Session, c: Case, values: dict, user: User) -> list:
    """按与 PUT /{case_id} 相同的规则写系统字段 / 自定义字段，返回改动字段列表。"""
    custom_codes = {code for (code,) in db.query(FieldDef.code).filter(
        FieldDef.entity == 'case', FieldDef.is_system == 0).all()}
    changed = []
    extra = dict(c.extra or {})
    for key, val in (values or {}).items():
        if key in STORED_FIELDS:
            if key in NUMERIC_FIELDS:
                if val in (None, ''):
                    val = None
                else:
                    try:
                        val = Decimal(str(val))
                    except InvalidOperation:
                        raise HTTPException(status_code=400, detail="字段 %s 需要数值，收到：%s" % (key, val))
            elif key in INT_FIELDS:
                if val in (None, ''):
                    val = None
                else:
                    try:
                        val = int(float(val))
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=400, detail="字段 %s 需要整数，收到：%s" % (key, val))
            elif key in date_normalize.DATE_FIELDS:
                # 日期字段写入前统一规范（工作台推来的 2026.09.02 → 2026-09-02）
                val = date_normalize.normalize_date_str(None if val is None else str(val))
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
    c.updated_by = user.id
    # 显式刷新版本时间：模型虽有 onupdate=func.now()，但同值写入时 SQLAlchemy 可能不发 UPDATE，
    # 显式赋值可保证每次 push 写入后版本时间可靠前进
    c.updated_at = datetime.now()
    return changed


@router.get("/grid", response_model=dict)
def grid_cases(db: Session = Depends(get_db),
               current_user_id: int = Depends(get_current_user_id)):
    """全量案件视图（给工作台同步本地缓存用）：按来源表分表，列字母与字段顺序一一对应。

    列顺序与原「主表」在线表一致（含计算列「已服务天数」占位），
    这样工作台里按列字母配置的权限/映射切库后照旧生效；「材料状态」追加在最后。
    """
    import re as _re
    from datetime import date as _date

    def col_letter(n: int) -> str:
        s = ''
        n += 1
        while n:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s

    def service_days_of(text) -> str:
        m = _re.match(r'^\s*(\d{4})\s*[年/\-.]\s*(\d{1,2})\s*[月/\-.]\s*(\d{1,2})', str(text or ''))
        if not m:
            return ''
        try:
            start = _date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return ''
        return str(max(0, (_date.today() - start).days))

    cols = [(code, label, computed) for (code, label, ftype, computed, _help) in CASE_FIELD_SEED
            if ftype != 'json']
    headers = [{"letter": col_letter(i), "title": label} for i, (_c, label, _p) in enumerate(cols)]
    sheets = {}
    q = (db.query(Case).filter(Case.is_deleted == 0)
         .order_by(Case.source_sheet, Case.source_row))
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
            svc_ids = db.query(Service.id).filter(Service.owner_id.in_(ids))
            q = q.filter(or_(Case.customer_id.in_(cust_ids), Case.service_id.in_(svc_ids),
                             Case.created_by.in_(ids)))
    for c in q.all():
        ent = sheets.setdefault(c.source_sheet, {
            "headers": headers, "rows": {}, "row_colors": {},
            "row_ids": {}, "row_versions": {},
        })
        rkey = str(c.source_row)
        # 行号 -> 案件ID / 版本时间并行映射，供工作台 push 携带 case_id 与 base_updated_at 防覆盖
        ent["row_ids"][rkey] = int(c.id)
        ent["row_versions"][rkey] = c.updated_at.isoformat() if c.updated_at else None
        if c.row_color:
            ent.setdefault("row_colors", {})[rkey] = c.row_color
        row = {}
        for i, (code, _label, computed) in enumerate(cols):
            if computed:
                v = service_days_of(getattr(c, 'service_start_date', None)) if code == 'service_days' else ''
            else:
                v = _cell_str(getattr(c, code, None))
            if v != '':
                row[col_letter(i)] = v
        if row:
            ent["rows"][rkey] = row
    return {"code": 200, "message": "查询成功",
            "data": {"sheets": sheets, "sheets_order": list(SOURCE_SHEETS)}}


@router.post("/color", response_model=dict)
def set_row_color(body: SyncColorBody, db: Session = Depends(get_db),
                  current_user_id: int = Depends(get_current_user_id)):
    """工作台行标色落库（按来源表 + 原行号）：color 为 ARGB，传空表示清除。"""
    c = _get_case_by_source(db, body.sheet, body.row)
    check_scope_by_uid(db, current_user_id, 'case', c, '案件')
    color = (body.color or '').strip().upper()
    allowed = {'', 'FFFF4D4D', 'FF33CC33', 'FFFFD400', 'FF4D94FF'}
    if color not in allowed:
        raise HTTPException(status_code=400, detail='不支持的标色：%s' % body.color)
    c.row_color = color
    c.updated_by = current_user_id
    user = db.query(User).filter(User.id == current_user_id).first()
    db.add(OperationLog(user_id=current_user_id, username=user.username if user else None,
                        operation_type='UPDATE', module='cases',
                        description='工作台设置 %s 第%s行 行标色：%s' % (
                            body.sheet, body.row, color or '清除'),
                        request_method='POST', status='success'))
    db.commit()
    return {"code": 200, "message": "更新成功",
            "data": {"sheet": body.sheet, "row": body.row, "color": c.row_color or ''}}


@router.get("/lookup", response_model=dict)
def lookup_case(sheet: str, row: int, db: Session = Depends(get_db),
                current_user_id: int = Depends(get_current_user_id)):
    """按来源表 + 行号查案件（含跟进记录）。"""
    c = _get_case_by_source(db, sheet, row)
    check_scope_by_uid(db, current_user_id, 'case', c, '案件')
    notes = (db.query(CaseNote).filter(CaseNote.case_id == c.id, CaseNote.is_deleted == 0)
             .order_by(CaseNote.id.desc()).all())
    data = case_dict(c)
    data["notes"] = [note_dict(n) for n in notes]
    return {"code": 200, "message": "查询成功", "data": data}


@router.post("/push", response_model=dict)
def push_case(body: SyncPushBody, db: Session = Depends(get_db),
              current_user_id: int = Depends(get_current_user_id)):
    """写入案件字段（工作台按 sheet+row 同步；可选 case_id 定位与 base_updated_at 防覆盖）。

    兼容与并发规则：
    - 提供 case_id 时优先按 Case.id == case_id 且 is_deleted==0 定位，查不到返回 404；
      未传 case_id 时沿用来源表 + 行号定位（不传新字段时行为与原来完全一致）。
    - 提供 base_updated_at 时解析 ISO 时间与服务端 updated_at 比较，服务端更新时间比 base
      晚超过 2 秒容差时返回 HTTP 409 且不覆盖数据。
    - 权限 check_scope_by_uid 始终执行。
    """
    if body.case_id is not None:
        c = db.query(Case).filter(Case.id == body.case_id, Case.is_deleted == 0).first()
        if not c:
            raise HTTPException(status_code=404, detail=f"案件不存在：ID {body.case_id}")
    else:
        if body.sheet is None or body.row is None:
            raise HTTPException(status_code=422, detail="未提供 case_id 时必须提供 sheet 和 row")
        c = _get_case_by_source(db, body.sheet, body.row)
    check_scope_by_uid(db, current_user_id, 'case', c, '案件')

    if body.base_updated_at:
        raw_base = body.base_updated_at.strip()
        try:
            base_dt = datetime.fromisoformat(raw_base)
        except ValueError:
            raise HTTPException(status_code=400, detail="base_updated_at 时间格式无效，请使用 ISO 8601 格式")
        if base_dt.tzinfo is not None:
            base_dt = base_dt.astimezone().replace(tzinfo=None)
        if c.updated_at is not None and (c.updated_at - base_dt).total_seconds() > SYNC_TIME_TOLERANCE_SECONDS:
            cur_str = c.updated_at.strftime('%Y-%m-%d %H:%M:%S')
            raise HTTPException(
                status_code=409,
                detail=f"服务端现值已更新：当前 updated_at={cur_str}，晚于客户端 base_updated_at={body.base_updated_at}，"
                       f"为避免覆盖他人修改，请刷新获取服务端现值后重试",
            )

    user = db.query(User).filter(User.id == current_user_id).first()
    custom_codes = {code for (code,) in db.query(FieldDef.code).filter(
        FieldDef.entity == 'case', FieldDef.is_system == 0).all()}
    target_keys = [k for k in (body.values or {}).keys() if k in STORED_FIELDS or k in custom_codes]
    before_snap = {k: (getattr(c, k, None) if k in STORED_FIELDS else (c.extra or {}).get(k))
                   for k in target_keys}
    changed = _apply_case_values(db, c, body.values, user)
    after_snap = {k: (getattr(c, k, None) if k in STORED_FIELDS else (c.extra or {}).get(k))
                  for k in target_keys}

    log_sheet = body.sheet if body.sheet is not None else (c.source_sheet or '')
    log_row = body.row if body.row is not None else c.source_row
    summary = '工作台写入 %s 第%s行（%s）：%s' % (
        log_sheet, log_row, c.customer_name or '', ','.join(changed))
    log_change(db, current_user_id, 'cases', 'UPDATE', summary,
               before=before_snap, after=after_snap, labels=CASE_FIELD_LABELS)
    db.commit()
    db.refresh(c)
    return {"code": 200, "message": "更新成功",
            "data": {"id": c.id, "changed": changed, "case": case_dict(c)}}


@router.post("/note", response_model=dict)
def push_note(body: SyncNoteBody, db: Session = Depends(get_db),
              current_user_id: int = Depends(get_current_user_id)):
    """按来源表 + 行号追加跟进记录（工作台备注落库接口）。"""
    c = _get_case_by_source(db, body.sheet, body.row)
    check_scope_by_uid(db, current_user_id, 'case', c, '案件')
    content = (body.content or '').strip()
    if not content:
        raise HTTPException(status_code=400, detail="跟进内容不能为空")
    user = db.query(User).filter(User.id == current_user_id).first()
    author = (body.author or '').strip() or (
        (user.real_name or user.username) if user else '')
    note = CaseNote(case_id=c.id, content=content,
                    note_date=(body.note_date or '').strip() or datetime.now().strftime('%Y-%m-%d'),
                    author=author, client=c.customer_name, debtor=c.debtor_name,
                    case_no=c.case_no, created_by=current_user_id)
    db.add(note)
    db.add(OperationLog(user_id=current_user_id, username=user.username if user else None,
                        operation_type='CREATE', module='case_notes',
                        description='工作台新增 %s 第%s行 跟进记录' % (body.sheet, body.row),
                        request_method='POST', status='success'))
    db.commit()
    db.refresh(note)
    return {"code": 200, "message": "添加成功", "data": note_dict(note)}


@router.get("/{case_id}", response_model=dict)
async def get_case(case_id: int, db: Session = Depends(get_db),
                   current_user_id: int = Depends(get_current_user_id)):
    """案件详情（含跟进记录）"""
    c = _get_case_scoped(db, case_id, current_user_id)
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
    c = _get_case_scoped(db, case_id, current_user_id)
    custom_codes = {code for (code,) in db.query(FieldDef.code).filter(
        FieldDef.entity == 'case', FieldDef.is_system == 0).all()}
    changed = []
    target_keys = [k for k in (body.values or {}).keys() if k in STORED_FIELDS or k in custom_codes]
    before_snap = {k: (getattr(c, k, None) if k in STORED_FIELDS else (c.extra or {}).get(k))
                   for k in target_keys}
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
            elif key in date_normalize.DATE_FIELDS:
                # 日期字段写入前统一规范（2026年4月1日 → 2026-04-01）
                val = date_normalize.normalize_date_str(None if val is None else str(val))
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
    # 显式刷新版本时间，保证 PUT 修改后 updated_at 一定前进
    c.updated_at = datetime.now()
    after_snap = {k: (getattr(c, k, None) if k in STORED_FIELDS else (c.extra or {}).get(k))
                  for k in target_keys}
    summary = '修改案件 #%s（%s）字段：%s' % (case_id, c.customer_name or '', ','.join(changed))
    log_change(db, current_user_id, 'cases', 'UPDATE', summary,
               before=before_snap, after=after_snap, labels=CASE_FIELD_LABELS)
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
    c = _get_case_scoped(db, case_id, current_user_id)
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
    _get_case_scoped(db, case_id, current_user_id)
    notes = (db.query(CaseNote).filter(CaseNote.case_id == case_id, CaseNote.is_deleted == 0)
             .order_by(CaseNote.id.desc()).all())
    return {"code": 200, "message": "查询成功", "data": [note_dict(n) for n in notes]}
