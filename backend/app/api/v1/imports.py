"""
导入中心：简道云客户/跟踪记录等历史数据迁移（批次 → 原始数据暂存 → 字段映射执行 → 异常清单）
- 原始记录整条原样保存（import_raw.raw_json），失败可追溯重跑；
- 客户按名称/手机号/别名强制查重，重复的合并进现有客户档案（加别名）并记录跳过原因；
- 每次导入生成批次与逐行结果，异常行可直接在界面查看。
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, d, get_me, get_uid, next_no, log_op, parse_dt
from app.utils.textnorm import norm_text, norm_phone
from app.models.customer_ext import ImportBatch, ImportRaw, Contact, CustomerAlias
from app.models.customer import Customer
from app.models.follow_record import FollowRecord
from app.models.user import User
from app.schemas.customer import normalize_customer_status

router = APIRouter()  # -> /imports

SUPPORTED_FIELDS = {
    "customer": [
        ("name", "客户名称*", True), ("type", "客户类型(enterprise/individual)", False),
        ("level", "等级(A/B/C)", False), ("status", "状态(lead/intentional/negotiating/deal/lost)", False),
        ("source", "来源", False), ("contact_name", "联系人", False),
        ("contact_phone", "联系电话", False), ("contact_email", "邮箱", False),
        ("address", "地址", False), ("industry", "行业", False), ("scale", "规模", False),
        ("remark", "备注", False),
    ],
    "follow_record": [
        ("customer_name", "客户名称*（用于匹配客户）", True), ("content", "跟进内容*", True),
        ("follow_type", "方式(phone/visit/email/wechat/other)", False),
        ("result", "跟进结果", False), ("created_at", "跟进时间", False),
    ],
    "contact": [
        ("customer_name", "客户名称*（用于匹配客户）", True), ("name", "联系人姓名*", True),
        ("position", "职务", False), ("phone", "手机号", False), ("wechat", "微信", False),
        ("email", "邮箱", False),
    ],
}


def _batch_dict(b: ImportBatch):
    return {
        "id": b.id, "batch_no": b.batch_no, "source": b.source, "file_name": b.file_name,
        "status": b.status, "total_rows": b.total_rows, "success_rows": b.success_rows,
        "fail_rows": b.fail_rows, "remark": b.remark, "started_at": d(b.started_at),
        "finished_at": d(b.finished_at), "created_at": d(b.created_at),
    }


def _raw_dict(r: ImportRaw):
    return {
        "id": r.id, "batch_id": r.batch_id, "entity": r.entity, "raw_json": r.raw_json,
        "mapped_json": r.mapped_json, "status": r.status, "error": r.error,
        "target_table": r.target_table, "target_id": r.target_id, "created_at": d(r.created_at),
    }


@router.get("/fields", response_model=dict)
async def import_fields(uid: int = Depends(get_uid)):
    return ok({k: [{"field": f, "label": l, "required": req} for f, l, req in v]
               for k, v in SUPPORTED_FIELDS.items()})


@router.get("/batches", response_model=dict)
async def list_batches(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=1000),
                       db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(ImportBatch)
    total = q.count()
    rows = q.order_by(ImportBatch.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ok({"items": [_batch_dict(b) for b in rows], "total": total, "page": page,
               "page_size": page_size, "total_pages": (total + page_size - 1) // page_size})


@router.post("/batches", response_model=dict)
async def create_batch(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    rows = data.get('rows')
    if not isinstance(rows, list) or not rows:
        raise HTTPException(400, "导入数据不能为空（rows 需为对象数组）")
    entity = data.get('entity') or 'customer'
    if entity not in SUPPORTED_FIELDS:
        raise HTTPException(400, f"不支持的导入对象：{entity}")
    batch = ImportBatch(
        batch_no=next_no(db, 'import'), source=data.get('source') or 'other',
        file_name=data.get('file_name'), status='pending', total_rows=len(rows),
        success_rows=0, fail_rows=0, remark=data.get('remark'), created_by=me.id,
    )
    db.add(batch)
    db.flush()
    for row in rows:
        db.add(ImportRaw(batch_id=batch.id, entity=entity, raw_json=row if isinstance(row, dict) else {'value': row},
                         status='pending'))
    db.commit()
    db.refresh(batch)
    return ok(_batch_dict(batch), "批次已创建，请配置字段映射后执行导入")


@router.get("/batches/{batch_id}", response_model=dict)
async def batch_detail(batch_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    b = db.query(ImportBatch).filter(ImportBatch.id == batch_id).first()
    if not b:
        raise HTTPException(404, "导入批次不存在")
    raws = db.query(ImportRaw).filter(ImportRaw.batch_id == batch_id).all()
    stat = {}
    for r in raws:
        stat[r.status] = stat.get(r.status, 0) + 1
    entities = list({r.entity for r in raws})
    return ok({**_batch_dict(b), "entity": entities[0] if entities else None,
               "raw_stat": stat, "fields": {e: SUPPORTED_FIELDS.get(e, []) for e in entities}})


@router.get("/batches/{batch_id}/raws", response_model=dict)
async def batch_raws(batch_id: int, status: Optional[str] = Query(None), page: int = Query(1, ge=1),
                     page_size: int = Query(50, ge=1, le=1000), db: Session = Depends(get_db),
                     uid: int = Depends(get_uid)):
    q = db.query(ImportRaw).filter(ImportRaw.batch_id == batch_id)
    if status:
        q = q.filter(ImportRaw.status == status)
    total = q.count()
    rows = q.order_by(ImportRaw.id).offset((page - 1) * page_size).limit(page_size).all()
    return ok({"items": [_raw_dict(r) for r in rows], "total": total, "page": page,
               "page_size": page_size, "total_pages": (total + page_size - 1) // page_size})


def _find_customer_by_name(db: Session, name: str):
    n = norm_text(name)
    if not n:
        return None
    c = db.query(Customer).filter(Customer.is_deleted == 0, Customer.norm_name == n).first()
    if c:
        return c
    alias = db.query(CustomerAlias).filter(CustomerAlias.norm_alias == n, CustomerAlias.is_deleted == 0).first()
    if alias:
        c = db.query(Customer).filter(Customer.id == alias.customer_id, Customer.is_deleted == 0).first()
        if c:
            return c
    return None


def _map_row(raw_row: dict, mapping: dict, defaults: dict):
    out = {}
    for target, source in mapping.items():
        if not source:
            continue
        if source in raw_row and raw_row[source] not in (None, ''):
            out[target] = raw_row[source]
    for k, v in (defaults or {}).items():
        if out.get(k) in (None, '') and v not in (None, ''):
            out[k] = v
    return out


@router.post("/batches/{batch_id}/run", response_model=dict)
async def run_batch(batch_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    b = db.query(ImportBatch).filter(ImportBatch.id == batch_id).first()
    if not b:
        raise HTTPException(404, "导入批次不存在")
    mapping = data.get('mapping') or {}
    defaults = data.get('defaults') or {}
    if not mapping:
        raise HTTPException(400, "请先配置字段映射（mapping）")
    raws = db.query(ImportRaw).filter(ImportRaw.batch_id == batch_id, ImportRaw.status == 'pending') \
        .order_by(ImportRaw.id).all()
    before_status = b.status
    b.status = 'running'
    b.started_at = datetime.now()
    db.flush()
    success = 0
    fail = 0
    errors = []
    for r in raws:
        row = r.raw_json or {}
        mapped = _map_row(row, mapping, defaults)
        r.mapped_json = mapped
        try:
            if r.entity == 'customer':
                name = str(mapped.get('name') or '').strip()
                if not name:
                    raise ValueError("缺少客户名称")
                phone = str(mapped.get('contact_phone') or '').strip()
                norm = norm_text(name)
                dup = _find_customer_by_name(db, name)
                if not dup and phone:
                    dup = db.query(Customer).filter(Customer.is_deleted == 0,
                                                    Customer.parsed_phone == norm_phone(phone)).first()
                if dup:
                    if norm_text(dup.name) != norm:
                        if not db.query(CustomerAlias).filter(
                            CustomerAlias.customer_id == dup.id, CustomerAlias.norm_alias == norm,
                            CustomerAlias.is_deleted == 0).first():
                            db.add(CustomerAlias(customer_id=dup.id, alias=name, norm_alias=norm,
                                                 source='import', created_by=me.id))
                    r.status = 'skipped'
                    r.error = f"重复客户，已并入现有档案 #{dup.id}（{dup.name}）"
                    r.target_table = 'customers'
                    r.target_id = dup.id
                    fail += 1
                    errors.append({"raw_id": r.id, "row": row, "error": r.error})
                    db.commit()
                    continue
                c = Customer(
                    customer_no=next_no(db, 'customer'), name=name, norm_name=norm,
                    parsed_phone=norm_phone(phone) or None,
                    type=mapped.get('type') or 'enterprise', level=mapped.get('level') or 'C',
                    status=normalize_customer_status(mapped.get('status')) or 'lead',
                    source=mapped.get('source') or ('简道云导入' if b.source == 'jiandaoyun' else '导入'),
                    contact_name=mapped.get('contact_name'), contact_phone=phone or None,
                    contact_email=mapped.get('contact_email'), address=mapped.get('address'),
                    industry=mapped.get('industry'), scale=mapped.get('scale'),
                    remark=mapped.get('remark'), owner_id=me.id, department_id=me.dept_id,
                    created_by=me.id, updated_by=me.id,
                )
                db.add(c)
                db.flush()
                r.status = 'success'
                r.target_table = 'customers'
                r.target_id = c.id
                success += 1
            elif r.entity == 'follow_record':
                content = str(mapped.get('content') or '').strip()
                if not content:
                    raise ValueError("缺少跟进内容")
                cust_name = str(mapped.get('customer_name') or '').strip()
                cust = _find_customer_by_name(db, cust_name) if cust_name else None
                if not cust:
                    raise ValueError(f"找不到客户：{cust_name or '未填写'}")
                created_at = parse_dt(mapped.get('created_at')) or datetime.now()
                fr = FollowRecord(
                    customer_id=cust.id, follow_type=mapped.get('follow_type') or 'other',
                    follow_content=content, follow_result=mapped.get('result'),
                    created_by=me.id, created_at=created_at, is_valid=1,
                )
                db.add(fr)
                db.flush()
                if not cust.last_follow_at or created_at > cust.last_follow_at:
                    cust.last_follow_at = created_at
                r.status = 'success'
                r.target_table = 'follow_records'
                r.target_id = fr.id
                success += 1
            elif r.entity == 'contact':
                cname = str(mapped.get('name') or '').strip()
                if not cname:
                    raise ValueError("缺少联系人姓名")
                cust_name = str(mapped.get('customer_name') or '').strip()
                cust = _find_customer_by_name(db, cust_name) if cust_name else None
                if not cust:
                    raise ValueError(f"找不到客户：{cust_name or '未填写'}")
                ct = Contact(customer_id=cust.id, name=cname, position=mapped.get('position'),
                             phone=mapped.get('phone'), wechat=mapped.get('wechat'),
                             email=mapped.get('email'), is_primary=0, created_by=me.id)
                db.add(ct)
                db.flush()
                r.status = 'success'
                r.target_table = 'contacts'
                r.target_id = ct.id
                success += 1
            else:
                raise ValueError(f"不支持的导入对象：{r.entity}")
            db.commit()
        except Exception as e:  # 单行失败不影响整批，原因入异常清单
            rid = r.id
            db.rollback()
            r2 = db.query(ImportRaw).filter(ImportRaw.id == rid).first()
            if r2:
                r2.status = 'failed'
                r2.error = str(e)[:500]
                r2.mapped_json = mapped
                db.commit()
                errors.append({"raw_id": rid, "row": row, "error": r2.error})
            fail += 1
    b = db.query(ImportBatch).filter(ImportBatch.id == batch_id).first()
    b.status = 'done'
    b.success_rows = (b.success_rows or 0) + success
    b.fail_rows = (b.fail_rows or 0) + fail
    b.finished_at = datetime.now()
    # 复用原有 log_op（不重复新增同一动作的日志），补齐批次ID、文件名与状态前后、累计成功/失败条数
    log_op(
        db, me, '导入中心',
        f"执行导入批次 {b.batch_no}（批次ID {b.id}，文件 {b.file_name or '-'}）："
        f"状态 {before_status} → {b.status}，本次成功 {success}，失败/异常 {fail}"
        f"（累计成功 {b.success_rows}，累计失败 {b.fail_rows}）",
        'IMPORT',
    )
    db.commit()
    return ok({**_batch_dict(b), "errors": errors[:100], "error_count": len(errors)}, "导入执行完成")
