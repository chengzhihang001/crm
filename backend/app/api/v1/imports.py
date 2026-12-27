"""
导入中心：简道云客户/跟踪记录等历史数据迁移（批次 → 原始数据暂存 → 字段映射执行 → 异常清单）
- 原始记录整条原样保存（import_raw.raw_json），失败可追溯重跑；
- 客户按名称/手机号/别名强制查重，重复的合并进现有客户档案（加别名）并记录跳过原因；
- 每次导入生成批次与逐行结果，异常行可直接在界面查看。
"""
import re
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, d, get_me, get_uid, next_no, log_op, parse_dt, scope_user_ids
from app.utils.textnorm import norm_text, norm_phone
from app.models.customer_ext import ImportBatch, ImportRaw, Contact, CustomerAlias
from app.models.customer import Customer, CustomerTag
from app.models.follow_record import FollowRecord
from app.models.opportunity import SalesOpportunity, Contract
from app.models.basedata import PoolLog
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
        ("remark", "备注", False), ("tag_names", "业务标签", False),
        ("pool_group", "所属公海", False),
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
    "opportunity": [
        ("name", "商机名称", False), ("customer_name", "客户名称*（用于匹配客户）", True),
        ("stage", "销售阶段", False), ("expected_amount", "预计成交金额", False),
        ("expected_close_date", "预计成交日期", False),
        ("win_probability", "赢率", False), ("lost_reason", "输单原因", False),
        ("owner_name", "销售负责人", False),
    ],
    "contract": [
        ("name", "合同名称", False), ("customer_name", "客户名称*（用于匹配客户）", True),
        ("contract_no", "合同编号", False), ("type", "合同类型", False),
        ("amount", "合同金额", False),
        ("sign_date", "签订日期", False), ("start_date", "开始日期", False),
        ("end_date", "结束日期", False), ("approval_status", "审批状态", False),
    ],
}

# 简道云中文表头候选别名（按优先级排序；英文目标字段名自动作为兜底候选）
_JDY_ALIASES: dict[str, dict[str, list[str]]] = {
    "customer": {
        "name": ["客户名称"],
        "customer_no": ["客户编码", "客户编号"],
        "contact_name": ["客户联系人", "联系人姓名"],
        "contact_phone": ["联系人手机", "联系人手机号", "手机"],
        "source": ["客户来源"],
        "level": ["客户级别", "客户等级"],
        "status": ["客户状态"],
        "industry": ["所属行业"],
        "address": ["客户地址"],
        "remark": ["备注"],
        "tag_names": ["客户分类"],
        "pool_group": ["所属公海"],
        "owner_name": ["销售负责人", "负责人", "归属人"],
        "type": ["客户类型"],
        "contact_email": ["联系邮箱", "邮箱"],
        "scale": ["企业规模", "规模"],
    },
    "follow_record": {
        "content": ["跟进记录", "跟进内容"],
        "customer_name": ["客户名称"],
        "follow_type": ["跟进方式"],
        "result": ["跟进结果"],
        "created_at": ["跟进时间"],
        "owner_name": ["跟进人", "归属人"],
    },
    "contact": {
        "name": ["联系人姓名"],
        "customer_name": ["客户名称"],
        "phone": ["联系人手机号", "联系人手机", "手机"],
        "position": ["职务"],
        "wechat": ["微信号"],
        "email": ["邮箱"],
    },
    "opportunity": {
        "name": ["商机名称"],
        "customer_name": ["客户名称"],
        "stage": ["销售阶段", "阶段类型"],
        "expected_amount": ["预计成交价", "预计金额", "商机金额"],
        "expected_close_date": ["预计成交日期", "预计成交时间", "预计签约日期"],
        "win_probability": ["赢率"],
        "lost_reason": ["输单原因"],
        "owner_name": ["销售负责人"],
    },
    "contract": {
        "name": ["销售订单名称", "合同名称"],
        "customer_name": ["客户名称"],
        "type": ["合同类型"],
        "amount": ["销售订单金额/元", "订单合同价", "销售订单金额", "合同金额"],
        "sign_date": ["订单签订日期", "签订日期"],
        "start_date": ["合同开始日期"],
        "end_date": ["合同结束日期", "订单交付日期"],
        "approval_status": ["审批结果"],
    },
}


def _non_empty_cell(value: Any) -> bool:
    """判断导入单元格值是否为非空值（数值 0 视为有效值）。"""
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def jdy_auto_mapping(entity: str, sample_row: dict) -> dict:
    """根据简道云样本行的中文表头自动生成“目标字段 -> 源表头”映射。

    对每个目标字段按候选表头优先级取样本行中第一个值非空的列名；若中文表头均未命中，
    兼容样本行已使用英文目标字段名（如 name、amount）的情况。

    Args:
        entity: 目标实体（customer/follow_record/contact/opportunity/contract）。
        sample_row: 简道云导出的一行原始字典数据。

    Returns:
        dict: 形如 {target_field: source_header} 的映射字典。
    """
    if not isinstance(sample_row, dict):
        return {}
    alias_map = _JDY_ALIASES.get(entity, {})
    supported_keys = [f for f, _, _ in SUPPORTED_FIELDS.get(entity, [])]
    targets = list(dict.fromkeys(supported_keys + list(alias_map.keys())))

    result: dict[str, str] = {}
    for target in targets:
        candidates = list(alias_map.get(target, []))
        if target not in candidates:
            candidates.append(target)
        for header in candidates:
            if header in sample_row and _non_empty_cell(sample_row[header]):
                result[target] = header
                break
    return result


def _parse_import_dt(value: Any) -> Optional[datetime]:
    """宽松解析导入日期，兼容 Excel 40000~60000 浮点日期序列号。"""
    if value in (None, ''):
        return None
    dt = parse_dt(value)
    if dt is not None:
        return dt
    try:
        num = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if 40000 <= num <= 60000:
        return datetime(1899, 12, 30) + timedelta(days=num)
    return None


def _parse_import_amount(value: Any) -> Decimal:
    """解析导入金额，支持逗号、人民币符号、元、末尾“万”等单位。

    Raises:
        ValueError: 金额格式非法时抛出中文错误。
    """
    if value in (None, ''):
        return Decimal('0')
    if isinstance(value, Decimal):
        return value
    try:
        s = str(value).strip().replace(',', '').replace('，', '')
        s = s.replace('元', '').replace('¥', '').replace('￥', '').replace(' ', '')
        multiplier = Decimal('10000') if s.endswith('万') else Decimal('1')
        if s.endswith('万'):
            s = s[:-1]
        return Decimal(s) * multiplier
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"金额格式不正确：{value}") from exc


def _parse_import_probability(value: Any) -> Optional[int]:
    """解析赢率（支持 '30%'、0~1 小数或 0~100 数字），返回 0~100 整数。"""
    if value in (None, ''):
        return None
    has_pct = isinstance(value, str) and value.strip().endswith('%')
    s = str(value).strip()
    if has_pct:
        s = s[:-1].strip()
    try:
        num = float(s)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"赢率格式不正确：{value}") from exc
    if not has_pct and 0 < num <= 1:
        num *= 100
    return max(0, min(100, int(round(num))))


def _map_import_level(value: Any) -> str:
    """将 'B2类客户'、'C类客户' 等等级归一化为 A/B/C。"""
    s = str(value or '').strip().upper()
    if s[:1] in ('A', 'B', 'C'):
        return s[:1]
    return 'C'


def _map_import_customer_status(value: Any) -> str:
    """将简道云中文客户状态映射为标准客户状态编码。"""
    s = str(value or '').strip()
    cn_map = {
        '潜在客户': 'lead', '线索': 'lead', '线索客户': 'lead',
        '意向客户': 'intentional', '商机客户': 'intentional', '意向': 'intentional',
        '洽谈客户': 'negotiating', '洽谈': 'negotiating',
        '成交客户': 'deal', '成交': 'deal',
        '流失客户': 'lost', '流失': 'lost',
    }
    if s in cn_map:
        return cn_map[s]
    try:
        return normalize_customer_status(s) or 'lead'
    except ValueError:
        return 'lead'


def _map_import_follow_type(value: Any) -> str:
    """将中文跟进方式映射为 phone/visit/wechat/email/other。"""
    s = str(value or '').strip()
    low = s.lower()
    if low in ('phone', 'visit', 'wechat', 'email', 'other'):
        return low
    if any(k in s for k in ('电话', '电销', '外呼')):
        return 'phone'
    if any(k in s for k in ('拜访', '上门')):
        return 'visit'
    if '微信' in s:
        return 'wechat'
    if any(k in s for k in ('邮件', '邮箱')):
        return 'email'
    return 'other'


def _map_import_opp_stage(value: Any) -> str:
    """将简道云销售阶段文本映射为标准商机阶段编码。"""
    s = str(value or '').strip()
    low = s.lower()
    legal = {'lead', 'qualified', 'proposal', 'negotiation', 'closed_won', 'closed_lost'}
    if low in legal:
        return low
    if '赢单' in s or '成交' in s:
        return 'closed_won'
    if '输单' in s or '流失' in s:
        return 'closed_lost'
    if '需求发现' in s or '线索' in s:
        return 'lead'
    if '方案' in s or '报价' in s or '进行中' in s:
        return 'proposal'
    if '资质' in s:
        return 'qualified'
    if '谈判' in s:
        return 'negotiation'
    return 'lead'


def _map_import_approval_status(value: Any) -> str:
    """将审批结果中文文本映射为 approved/pending/rejected/none。"""
    s = str(value or '').strip()
    low = s.lower()
    if low in ('approved', 'pending', 'rejected', 'none'):
        return low
    if '无需审批' in s:
        return 'none'
    if any(k in s for k in ('不通过', '拒绝', '驳回')):
        return 'rejected'
    if '通过' in s:
        return 'approved'
    if '审批中' in s or '待审批' in s:
        return 'pending'
    return 'approved'


def _match_owner_user_id(db: Session, owner_name: Any, default_user_id: int) -> int:
    """按真实姓名匹配用户 ID，未匹配到时返回默认用户 ID。"""
    name = str(owner_name or '').strip()
    if name:
        user = db.query(User).filter(
            User.real_name == name, User.is_deleted == 0
        ).first()
        if user:
            return user.id
    return default_user_id


def _resolve_customer_tags(db: Session, tag_names_raw: Any) -> list[CustomerTag]:
    """解析标签字符串（支持 /、、,、空格分隔），查找或创建标签对象列表。"""
    if tag_names_raw in (None, ''):
        return []
    parts = [p.strip() for p in re.split(r'[/、,，\s]+', str(tag_names_raw)) if p.strip()]
    tags: list[CustomerTag] = []
    seen: set[str] = set()
    for part in parts:
        name = part[:50]
        if not name or name in seen:
            continue
        seen.add(name)
        tag = db.query(CustomerTag).filter(CustomerTag.name == name).first()
        if not tag:
            tag = CustomerTag(name=name, color='#1890ff', status=1, is_deleted=0)
            db.add(tag)
            db.flush()
        tags.append(tag)
    return tags


def _import_opportunity_no(db: Session, raw_id: int) -> str:
    """生成不超过 20 字符的唯一商机编号（OP + 18 位原始行 ID）。"""
    base_num = int(raw_id) % (10 ** 18)
    while True:
        candidate = f"OP{base_num:018d}"
        if not db.query(SalesOpportunity.id).filter(
            SalesOpportunity.opportunity_no == candidate
        ).first():
            return candidate
        base_num = (base_num + 1) % (10 ** 18)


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
    batch_source = 'jiandaoyun' if data.get('preset') == 'jiandaoyun' else (data.get('source') or 'other')
    batch = ImportBatch(
        batch_no=next_no(db, 'import'), source=batch_source,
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
async def run_batch(batch_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)) -> dict:
    """执行导入批次（简道云批次支持自动表头映射，普通批次沿用显式映射）。"""
    from app.api.v1.opportunities import _create_contract_record

    b = db.query(ImportBatch).filter(ImportBatch.id == batch_id).first()
    if not b:
        raise HTTPException(404, "导入批次不存在")
    body = data or {}
    mapping = dict(body.get('mapping') or {})
    defaults = body.get('defaults') or {}
    raws = db.query(ImportRaw).filter(ImportRaw.batch_id == batch_id, ImportRaw.status == 'pending') \
        .order_by(ImportRaw.id).all()

    is_jdy = (
        body.get('preset') == 'jiandaoyun'
        or defaults.get('preset') == 'jiandaoyun'
        or b.source == 'jiandaoyun'
    )
    if is_jdy:
        entity_name = raws[0].entity if raws else None
        sample_row = raws[0].raw_json if raws and isinstance(raws[0].raw_json, dict) else None
        if sample_row is None:
            first_raw = db.query(ImportRaw).filter(ImportRaw.batch_id == batch_id) \
                .order_by(ImportRaw.id).first()
            if first_raw is not None:
                entity_name = entity_name or first_raw.entity
                sample_row = first_raw.raw_json if isinstance(first_raw.raw_json, dict) else {}
        auto_mapping = jdy_auto_mapping(entity_name or 'customer', sample_row or {})
        merged_mapping = dict(auto_mapping)
        # 调用方非空映射值优先覆盖自动映射，未传字段由自动映射补齐
        for k, v in mapping.items():
            if v not in (None, ''):
                merged_mapping[k] = v
        mapping = merged_mapping

    if not mapping:
        raise HTTPException(400, "请先配置字段映射（mapping）")

    before_status = b.status
    b.status = 'running'
    b.started_at = datetime.now()
    db.flush()
    success = 0
    fail = 0
    errors = []
    now_dt = datetime.now()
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

                pool_group = str(mapped.get('pool_group') or '').strip()
                in_pool_explicit = defaults.get('is_in_pool') in (1, '1', True)
                owner_uid = _match_owner_user_id(db, mapped.get('owner_name'), me.id)
                c = Customer(
                    customer_no=next_no(db, 'customer'), name=name, norm_name=norm,
                    parsed_phone=norm_phone(phone) or None,
                    type=mapped.get('type') or 'enterprise',
                    level=_map_import_level(mapped.get('level')),
                    status=_map_import_customer_status(mapped.get('status')),
                    source=mapped.get('source') or ('简道云导入' if b.source == 'jiandaoyun' else '导入'),
                    contact_name=mapped.get('contact_name'), contact_phone=phone or None,
                    contact_email=mapped.get('contact_email'), address=mapped.get('address'),
                    industry=mapped.get('industry'), scale=mapped.get('scale'),
                    remark=mapped.get('remark'),
                    owner_id=None if in_pool_explicit else owner_uid,
                    is_in_pool=1 if in_pool_explicit else 0,
                    pool_entered_at=now_dt if in_pool_explicit else None,
                    department_id=me.dept_id,
                    extra_json={},
                    created_by=me.id, updated_by=me.id,
                )
                db.add(c)
                db.flush()
                if pool_group:
                    merged_extra = dict(c.extra_json or {})
                    merged_extra['pool_group'] = pool_group
                    c.extra_json = merged_extra
                tags = _resolve_customer_tags(db, mapped.get('tag_names'))
                for tag in tags:
                    if tag not in c.tags:
                        c.tags.append(tag)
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
                created_at = _parse_import_dt(mapped.get('created_at')) or datetime.now()
                fr = FollowRecord(
                    customer_id=cust.id,
                    follow_type=_map_import_follow_type(mapped.get('follow_type')),
                    follow_content=content,
                    follow_result=(str(mapped.get('result'))[:50] if mapped.get('result') is not None else None),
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
            elif r.entity == 'opportunity':
                cust_name = str(mapped.get('customer_name') or '').strip()
                cust = _find_customer_by_name(db, cust_name) if cust_name else None
                if not cust:
                    raise ValueError("客户不存在，请先导入客户")
                stage = _map_import_opp_stage(mapped.get('stage'))
                expected_amount = _parse_import_amount(mapped.get('expected_amount'))
                win_prob = _parse_import_probability(mapped.get('win_probability'))
                opp_name = str(mapped.get('name') or '').strip()[:100] or f"{cust.name} 商机"[:100]
                owner_uid = _match_owner_user_id(db, mapped.get('owner_name'), me.id)
                opp_expected_close = _parse_import_dt(mapped.get('expected_close_date'))
                opp = SalesOpportunity(
                    opportunity_no=_import_opportunity_no(db, r.id),
                    customer_id=cust.id, name=opp_name, stage=stage,
                    source='简道云导入' if b.source == 'jiandaoyun' else '导入',
                    expected_amount=expected_amount, win_probability=win_prob,
                    expected_close_date=(opp_expected_close.date() if opp_expected_close else None),
                    lost_reason=(str(mapped.get('lost_reason'))[:255] if mapped.get('lost_reason') else None),
                    owner_id=owner_uid, created_by=me.id, updated_by=me.id, is_deleted=0,
                )
                if stage == 'closed_won':
                    opp.actual_amount = expected_amount
                    opp.actual_close_date = now_dt.date()
                    if opp.win_probability is None:
                        opp.win_probability = 100
                elif stage == 'closed_lost' and opp.win_probability is None:
                    opp.win_probability = 0
                db.add(opp)
                db.flush()
                r.status = 'success'
                r.target_table = SalesOpportunity.__tablename__
                r.target_id = opp.id
                success += 1
            elif r.entity == 'contract':
                cust_name = str(mapped.get('customer_name') or '').strip()
                cust = _find_customer_by_name(db, cust_name) if cust_name else None
                if not cust:
                    raise ValueError("客户不存在，请先导入客户")
                sign_dt = _parse_import_dt(mapped.get('sign_date'))
                start_dt = _parse_import_dt(mapped.get('start_date'))
                end_dt = _parse_import_dt(mapped.get('end_date'))
                raw_order_no = mapped.get('contract_no') or row.get('销售订单编号') or row.get('合同编号')
                ct_payload = {
                    'name': str(mapped.get('name') or '').strip() or None,
                    'type': str(mapped.get('type') or '').strip()[:50] or '服务合同',
                    'amount': _parse_import_amount(mapped.get('amount')),
                    'sign_date': sign_dt.date() if sign_dt else None,
                    'start_date': start_dt.date() if start_dt else None,
                    'end_date': end_dt.date() if end_dt else None,
                    'approval_status': _map_import_approval_status(mapped.get('approval_status')),
                    'contract_no': raw_order_no,
                }
                contract = _create_contract_record(db, cust, ct_payload, me.id)
                r.status = 'success'
                r.target_table = Contract.__tablename__
                r.target_id = contract.id
                success += 1
            else:
                raise ValueError(f"不支持的导入对象：{r.entity}")
            db.commit()
        except Exception as e:  # 单行失败不影响整批，原因入异常清单
            rid = r.id
            db.rollback()
            err_msg = str(e.detail) if isinstance(e, HTTPException) and e.detail else str(e)
            r2 = db.query(ImportRaw).filter(ImportRaw.id == rid).first()
            if r2:
                r2.status = 'failed'
                r2.error = err_msg[:500]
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
    return ok({
        **_batch_dict(b), "errors": errors[:100], "error_count": len(errors),
        "mapping": mapping,
    }, "导入执行完成")


# ============================ 历史数据清理（僵尸客户筛选） ============================
# 背景：简道云 1.9 万客户中大量为无商机、无合同、长期未跟进的低质线索，全量导入会拖慢系统。
# 由于「是否产生商机/合同」只有在商机、合同批次导入完成后才可知，因此清理放在导入之后执行，
# 与导入顺序无关：先预览统计，再确认执行（入公海归档或软删除），绝不静默处理。

CLEANUP_MAX_ONCE = 2000


def _cleanup_query(db: Session, months: int):
    """构建僵尸客户查询：无商机、无合同、且最近跟进早于 N 个月（或从未跟进）。

    Args:
        db: 数据库会话。
        months: 跟进活跃期阈值（月），最近跟进在该窗口内视为有效客户。

    Returns:
        Query: 符合僵尸条件的在库客户查询对象。
    """
    months = max(1, int(months or 12))
    cutoff = datetime.now() - timedelta(days=months * 30)
    opp_sub = db.query(SalesOpportunity.customer_id).filter(
        SalesOpportunity.is_deleted == 0).distinct()
    ct_sub = db.query(Contract.customer_id).filter(
        Contract.is_deleted == 0).distinct()
    return db.query(Customer).filter(
        Customer.is_deleted == 0,
        Customer.status != 'deal',
        ~Customer.id.in_(opp_sub),
        ~Customer.id.in_(ct_sub),
        (Customer.last_follow_at.is_(None)) | (Customer.last_follow_at < cutoff),
    )


def _cleanup_guard(db: Session, me: User) -> None:
    """清理工具权限守卫：仅全数据范围用户（超管/管理员）可执行。"""
    if scope_user_ids(db, me) is not None:
        raise HTTPException(403, "仅管理员可执行历史数据清理")


def _cleanup_payload(db: Session, months: int, limit: int) -> dict:
    """组装清理预览返回体（只读，不修改任何数据）。"""
    # MySQL 不支持 NULLS FIRST 语法，用「IS NULL 优先 + 升序」实现从未跟进客户排前
    q = _cleanup_query(db, months).order_by(
        Customer.last_follow_at.is_(None).desc(), Customer.last_follow_at.asc(), Customer.id.asc())
    total = q.count()
    rows = q.limit(limit).all()
    owner_ids = {c.owner_id for c in rows if c.owner_id}
    owner_map = {}
    if owner_ids:
        owner_map = {u.id: (u.real_name or u.username)
                     for u in db.query(User).filter(User.id.in_(owner_ids)).all()}
    items = [{
        "id": c.id,
        "customer_no": c.customer_no,
        "name": c.name,
        "owner_name": owner_map.get(c.owner_id),
        "status": c.status,
        "last_follow_at": d(c.last_follow_at),
        "created_at": d(c.created_at),
    } for c in rows]
    return {"months": months, "total": total, "items": items}


@router.post("/cleanup/preview", response_model=dict)
async def cleanup_preview(
    data: dict = Body(...),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """预览僵尸客户：无商机、无合同、超过 N 个月未跟进（或从未跟进）的在库客户统计。"""
    _cleanup_guard(db, me)
    months = int(data.get('months') or 12)
    limit = min(int(data.get('limit') or 200), 2000)
    return ok(_cleanup_payload(db, months, limit))


@router.post("/cleanup/execute", response_model=dict)
async def cleanup_execute(
    data: dict = Body(...),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """执行历史数据清理：将命中的客户移入公海归档分组（默认）或软删除（仅超管）。

    Args:
        data: months（活跃期阈值，默认 12）、action（pool=入公海归档 / delete=软删除）、
              pool_group（归档分组名，默认「历史归档」）、customer_ids（可选，明确指定则
              按勾选执行并复核仍命中条件）、limit（未指定 IDs 时的单次上限）。
        db: 数据库会话。
        me: 当前登录用户。

    Returns:
        dict: 实际处理数量与动作说明。
    """
    _cleanup_guard(db, me)
    action = str(data.get('action') or 'pool')
    if action not in ('pool', 'delete'):
        raise HTTPException(400, "action 仅支持 pool（入公海归档）或 delete（软删除）")
    if action == 'delete' and not me.is_superuser:
        raise HTTPException(403, "软删除仅超级管理员可执行")

    months = int(data.get('months') or 12)
    pool_group = str(data.get('pool_group') or '历史归档').strip()[:30]
    raw_ids = data.get('customer_ids')
    base_q = _cleanup_query(db, months)
    if isinstance(raw_ids, list) and raw_ids:
        try:
            id_set = {int(x) for x in raw_ids if x is not None}
        except (TypeError, ValueError):
            raise HTTPException(400, "客户 ID 格式不正确")
        if not id_set:
            raise HTTPException(400, "请选择要清理的客户")
        base_q = base_q.filter(Customer.id.in_(id_set))
    else:
        limit = min(int(data.get('limit') or CLEANUP_MAX_ONCE), CLEANUP_MAX_ONCE)
        base_q = base_q.limit(limit)

    # 行锁逐条处理，避免与公海回收/认领等并发操作冲突
    rows = base_q.with_for_update().all()
    now_dt = datetime.now()
    processed = 0
    for c in rows:
        if action == 'pool':
            merged_extra = dict(c.extra_json or {})
            merged_extra['pool_group'] = pool_group
            old_owner = c.owner_id
            c.extra_json = merged_extra
            c.is_in_pool = 1
            c.owner_id = None
            c.pool_reason = 'manual'
            c.pool_entered_at = now_dt
            c.updated_by = me.id
            c.updated_at = now_dt
            db.add(PoolLog(
                customer_id=c.id, action='release', from_owner_id=old_owner, to_owner_id=None,
                reason='manual', operator_id=me.id,
                remark=f"导入历史清理：无商机/合同且超过{months}个月未跟进，归档至公海「{pool_group}」",
            ))
        else:
            c.is_deleted = 1
            c.updated_by = me.id
            c.updated_at = now_dt
        processed += 1

    if processed:
        log_op(
            db, me, '导入中心',
            f"历史数据清理：动作={('入公海归档「' + pool_group + '」' if action == 'pool' else '软删除')}，"
            f"阈值={months}个月未跟进，处理 {processed} 个客户",
            'IMPORT',
        )
    db.commit()
    return ok({
        "processed": processed,
        "action": action,
        "pool_group": pool_group if action == 'pool' else None,
    }, f"清理完成：共处理 {processed} 个客户")
