"""
API 公共工具：当前用户、统一响应、自动编号、数据范围、站内通知/提醒、操作日志
（主表定稿新增模块共用）
"""
import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional
from fastapi import Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.user import User
from app.models.basedata import CodeSequence, DictItem, PoolRule
from app.models.customer_ext import Notification, Reminder
from app.models.operation_log import OperationLog

DEFAULT_PREFIX = {
    'customer': 'KH', 'contract': 'HT', 'service': 'FW', 'case': 'AJ', 'payment': 'SK',
    'payout': 'FK', 'approval': 'SP', 'partner': 'HZ', 'expense': 'FY', 'referral': 'JJ',
    'transfer': 'HZ', 'import': 'DR', 'referral_payout': 'TC',
}


def get_uid(token: str = Depends(oauth2_scheme)) -> int:
    """从 access token 取当前用户ID（refresh 令牌与已吊销令牌一律拒绝）"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的令牌")
    return int(payload.get("sub"))


def get_active_uid(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> int:
    """校验令牌与账号状态后返回当前用户ID：不存在/已删除返回 401，已禁用返回 403。

    Args:
        token: Bearer 访问令牌。
        db: 数据库会话。

    Returns:
        int: 当前登录用户 ID。
    """
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的令牌")
    uid = int(payload.get("sub"))
    user = db.query(User).filter(User.id == uid, User.is_deleted == 0).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    if user.status != 1:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="用户已被禁用")
    return uid


def get_me(db: Session = Depends(get_db), uid: int = Depends(get_uid)) -> User:
    """获取当前登录用户；账号不存在返回 401，已禁用返回 403。"""
    user = db.query(User).filter(User.id == uid, User.is_deleted == 0).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
    if user.status != 1:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="用户已被禁用")
    return user


def ok(data=None, message="操作成功"):
    return {"code": 200, "message": message, "data": data}


def page_data(items, total, page, page_size):
    return {
        "items": items, "total": total, "page": page, "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size if page_size else 0,
    }


def num(v):
    """Decimal/None → float/None（JSON 序列化）"""
    if v is None:
        return None
    if isinstance(v, Decimal):
        return float(v)
    return v


def d(v):
    """日期/时间转字符串"""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    if hasattr(v, 'strftime'):
        return v.strftime('%Y-%m-%d')
    return str(v)


def parse_dt(v):
    """宽松解析 datetime/date 字符串"""
    if not v:
        return None
    if isinstance(v, datetime):
        return v
    if hasattr(v, 'year') and not hasattr(v, 'hour'):
        return datetime(v.year, v.month, v.day)
    s = str(v).strip().replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d', '%Y/%m/%d'):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            continue
    return None


def parse_date(v):
    dt = parse_dt(v)
    return dt.date() if dt else None


def next_no(db: Session, seq_key: str) -> str:
    """自动编号：前缀 + YYYYMMDD + '-' + 流水号（前缀从字典 code_prefix 取，可后台改）。

    并发安全：使用 MySQL 原子 UPSERT（INSERT ... ON DUPLICATE KEY UPDATE current_value =
    current_value + 1），由 (seq_key, period_key) 唯一索引保证同一序列串行递增，
    避免“先查后改”导致的重复编号与间隙锁死锁。

    Args:
        db: 数据库会话（由调用方负责提交事务）。
        seq_key: 编号序列键。

    Returns:
        str: 业务编号，例如 KH20261226-001。
    """
    p = db.query(DictItem).filter(
        DictItem.dict_type == 'code_prefix', DictItem.code == seq_key,
        DictItem.is_deleted == 0, DictItem.status == 1
    ).first()
    prefix = p.label if p else DEFAULT_PREFIX.get(seq_key, seq_key[:2].upper())
    period = datetime.now().strftime('%Y%m%d')
    table = CodeSequence.__table__
    # 原子递增：不存在则插入 current_value=1，存在则在最新值基础上 +1
    stmt = mysql_insert(CodeSequence).values(
        seq_key=seq_key, prefix=prefix, period_key=period, current_value=1, pad_width=3,
    ).on_duplicate_key_update(
        current_value=table.c.current_value + 1,
        prefix=prefix,
    )
    db.execute(stmt)
    row = db.query(CodeSequence.current_value, CodeSequence.pad_width).filter(
        CodeSequence.seq_key == seq_key, CodeSequence.period_key == period
    ).first()
    value = int(row[0]) if row and row[0] is not None else 1
    pad_width = int(row[1] or 3) if row else 3
    return f"{prefix}{period}-{value:0{pad_width}d}"


def get_rule(db: Session, key: str, default: int = 0) -> int:
    r = db.query(PoolRule).filter(PoolRule.rule_key == key).first()
    if not r:
        return default
    try:
        return int(r.rule_value)
    except (TypeError, ValueError):
        return default


def set_rule(db: Session, key: str, value, user_id=None):
    r = db.query(PoolRule).filter(PoolRule.rule_key == key).first()
    if not r:
        r = PoolRule(rule_key=key, rule_value=str(value), value_type='int')
        db.add(r)
    else:
        r.rule_value = str(value)
        r.updated_by = user_id
    db.flush()
    return r


def role_permissions(user: User):
    """返回权限点集合；仅超级管理员返回 None（不限制），普通用户按角色权限点并集，无权限点视为无权限"""
    if user.is_superuser:
        return None
    roles = [r for r in (user.roles or []) if r.status == 1 and not r.is_deleted]
    perms = set()
    for r in roles:
        p = r.permissions
        if not p:
            continue
        if isinstance(p, str):
            perms.update([x.strip() for x in p.split(',') if x.strip()])
        elif isinstance(p, list):
            perms.update([str(x).strip() for x in p if str(x).strip()])
    return perms


def effective_permissions(user: User):
    """传给前端的权限点列表；None 表示超级管理员不受限"""
    perms = role_permissions(user)
    return None if perms is None else sorted(perms)


def has_perm(user: User, code: str) -> bool:
    perms = role_permissions(user)
    if perms is None:
        return True
    if not code:
        return True
    if code in perms or '*' in perms:
        return True
    parts = code.split(':')
    # 支持 module:* 与 module:action:* 两种通配
    return f"{parts[0]}:*" in perms or (len(parts) > 2 and f"{parts[0]}:{parts[1]}:*" in perms)


def require_perm(code: str):
    """权限点依赖工厂：如 require_perm('finance:write')"""
    def checker(me: User = Depends(get_me)):
        if not has_perm(me, code):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"无权限：{code}")
        return me
    return checker


def perm_guard(module: str, check_get: bool = True, allow_paths=()):
    """路由级权限守卫：GET→module:view，写操作→module:write；check_get=False 时读接口只要求已登录；
    allow_paths 中的路径后缀（如 "/reports/dashboard"）对任意已登录用户放行。"""
    from fastapi import Request

    def checker(request: Request, me: User = Depends(get_me)):
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            if any(request.url.path.endswith(p) for p in allow_paths):
                return me
            if not check_get:
                return me
            code = f"{module}:view"
        else:
            code = f"{module}:write"
        if not has_perm(me, code):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"无权限：{code}")
        return me
    return checker


def _scope_ctx(db: Session, user: User):
    """返回 (mode, ids)：mode='all' 不限；'dept' 本部门成员；'self' 仅本人"""
    if user is None:
        return 'self', []
    if user.is_superuser:
        return 'all', None
    roles = [r for r in (user.roles or []) if r.status == 1 and not r.is_deleted]
    scopes = {(r.data_scope or 'self') for r in roles}
    if 'all' in scopes:
        return 'all', None
    if 'dept' in scopes and user.dept_id:
        ids = [r[0] for r in db.query(User.id).filter(User.dept_id == user.dept_id).all()]
        if user.id not in ids:
            ids.append(user.id)
        return 'dept', ids
    return 'self', [user.id]


def entity_in_scope(db: Session, user: User, entity: str, obj) -> bool:
    """判断单条业务数据是否在当前用户数据范围内（与各列表过滤口径一致，防按 ID 越权访问）。
    entity 取值：customer / service / case / payment / payout / expense / opportunity / contract /
    contact / alias / collaborator / follow_record / case_note / service_stage / payment_allocation / payment_plan / approval"""
    if obj is None:
        return True
    mode, ids = _scope_ctx(db, user)
    if mode == 'all':
        return True
    ids = ids or []

    from app.models.customer import Customer
    from app.models.service import Service
    from app.models.case import Case
    from app.models.payment import Payment
    from app.models.finance_ext import Payout, Expense
    from app.models.opportunity import SalesOpportunity, Contract
    from app.models.customer_ext import Approval

    def cust_ok(cid):
        return bool(cid) and db.query(Customer.id).filter(
            Customer.id == cid, Customer.owner_id.in_(ids)).first() is not None

    def svc_ok(sid):
        return bool(sid) and db.query(Service.id).filter(
            Service.id == sid, Service.owner_id.in_(ids)).first() is not None

    if entity == 'customer':
        return obj.owner_id in ids
    if entity == 'service':
        return obj.owner_id in ids
    if entity == 'case':
        return bool((obj.created_by in ids) or cust_ok(obj.customer_id) or svc_ok(obj.service_id))
    if entity == 'payment':
        return bool((obj.created_by in ids) or cust_ok(obj.customer_id))
    if entity == 'payout':
        return obj.created_by in ids
    if entity == 'expense':
        return obj.created_by in ids
    if entity == 'opportunity':
        return obj.owner_id in ids
    if entity == 'contract':
        return bool(cust_ok(obj.customer_id) or (obj.created_by in ids))
    if entity in ('contact', 'alias', 'collaborator', 'follow_record'):
        return cust_ok(getattr(obj, 'customer_id', None))
    if entity == 'case_note':
        c = db.query(Case).filter(Case.id == obj.case_id).first() if obj.case_id else None
        return bool(c and entity_in_scope(db, user, 'case', c))
    if entity == 'service_stage':
        s = db.query(Service).filter(Service.id == obj.service_id).first() if obj.service_id else None
        return bool(s and entity_in_scope(db, user, 'service', s))
    if entity == 'payment_allocation':
        p = db.query(Payment).filter(Payment.id == obj.payment_id).first() if obj.payment_id else None
        return bool(p and entity_in_scope(db, user, 'payment', p))
    if entity == 'payment_plan':
        cid = getattr(obj, 'contract_id', None)
        if cid:
            ct = db.query(Contract).filter(Contract.id == cid).first()
            if ct and entity_in_scope(db, user, 'contract', ct):
                return True
        return svc_ok(getattr(obj, 'service_id', None))
    if entity == 'approval':
        return bool((getattr(obj, 'applicant_id', None) in ids) or (getattr(obj, 'handler_id', None) == user.id))
    return True


def resolve_scoped_target(db: Session, user: User, entity_type: str, entity_id: int):
    """附件/评论等通用子资源：按 entity_type + entity_id 找到业务对象并做数据范围校验。
    找不到目标对象返回 404；越权返回 403；无需校验的类型（如 approval）放行。"""
    from app.models.customer import Customer
    from app.models.service import Service, ServiceStage
    from app.models.case import Case, CaseNote
    from app.models.payment import Payment, PaymentPlan
    from app.models.finance_ext import Payout, Expense, PaymentAllocation
    from app.models.opportunity import Contract
    from app.models.customer_ext import Contact
    from app.models.follow_record import FollowRecord
    from app.models.customer_ext import Approval

    mapping = {
        'customer': (Customer, 'customer', '客户'),
        'service': (Service, 'service', '服务单'),
        'case': (Case, 'case', '案件'),
        'payment': (Payment, 'payment', '收款单'),
        'payout': (Payout, 'payout', '付款单'),
        'expense': (Expense, 'expense', '费用单'),
        'contract': (Contract, 'contract', '合同'),
        'contact': (Contact, 'contact', '联系人'),
        'follow_record': (FollowRecord, 'follow_record', '跟进记录'),
        'case_note': (CaseNote, 'case_note', '案件跟进'),
        'service_stage': (ServiceStage, 'service_stage', '服务节点'),
        'payment_allocation': (PaymentAllocation, 'payment_allocation', '核销明细'),
        'payment_plan': (PaymentPlan, 'payment_plan', '回款计划'),
        'approval': (Approval, 'approval', '审批单'),
    }
    if entity_type not in mapping:
        return None
    model, entity, label = mapping[entity_type]
    obj = db.query(model).filter(model.id == entity_id).first()
    if obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label}不存在")
    ensure_in_scope(db, user, entity, obj, label)
    return obj


def ensure_in_scope(db: Session, user: User, entity: str, obj, label: str = "数据"):
    """单条记录越权校验：不在数据范围内直接 403"""
    if obj is not None and not entity_in_scope(db, user, entity, obj):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"无权访问该{label}（不在您的数据范围内）")
    return obj


def check_scope_by_uid(db: Session, uid, entity: str, obj, label: str = "数据"):
    """按 current_user_id 校验单条记录数据范围（供只持有 uid 的路由使用）"""
    me = db.query(User).filter(User.id == uid).first() if uid else None
    return ensure_in_scope(db, me, entity, obj, label)


def scope_user_ids(db: Session, user: User):
    """数据范围可见的用户ID列表；None 表示不限（超管或任一角色 data_scope=all）"""
    if user is None:
        return []
    if user.is_superuser:
        return None
    roles = [r for r in (user.roles or []) if r.status == 1 and not r.is_deleted]
    scopes = {(r.data_scope or 'self') for r in roles}
    if 'all' in scopes:
        return None
    if 'dept' in scopes and user.dept_id:
        ids = [r[0] for r in db.query(User.id).filter(User.dept_id == user.dept_id).all()]
        if user.id not in ids:
            ids.append(user.id)
        return ids
    return [user.id]


def apply_data_scope(query, model, user: User, owner_col: str = 'owner_id', dept_col: str = None):
    """按角色数据范围过滤：all 全部 / dept 本部门 / self 本人（默认 self）。"""
    ids = scope_user_ids(query.session, user)
    if ids is None:
        return query
    owner_attr = getattr(model, owner_col, None)
    cond = None
    if owner_attr is not None:
        cond = owner_attr.in_(ids)
    if dept_col and hasattr(model, dept_col) and user.dept_id:
        dept_cond = getattr(model, dept_col) == user.dept_id
        cond = or_(cond, dept_cond) if cond is not None else dept_cond
    return query.filter(cond) if cond is not None else query


def notify(db: Session, user_id, notif_type: str, title: str, content: str = None,
           biz_type: str = None, biz_id: int = None):
    """写站内通知（企微推送先记为 skipped，待接入自建应用后改为 pending）"""
    if not user_id:
        return None
    n = Notification(user_id=user_id, notif_type=notif_type, title=title, content=content,
                     biz_type=biz_type, biz_id=biz_id, wecom_push_status='skipped')
    db.add(n)
    db.flush()
    return n


def add_reminder(db: Session, owner_id, reminder_type: str, title: str, remind_at: datetime,
                 biz_type: str = None, biz_id: int = None, customer_id: int = None, content: str = None):
    r = Reminder(reminder_type=reminder_type, biz_type=biz_type, biz_id=biz_id,
                 customer_id=customer_id, title=title, content=content,
                 remind_at=remind_at or datetime.now(), owner_id=owner_id, status='pending')
    db.add(r)
    db.flush()
    return r


def log_op(db: Session, user: User, module: str, description: str, operation_type: str = 'CREATE'):
    try:
        db.add(OperationLog(
            user_id=user.id if user else None,
            username=user.username if user else None,
            operation_type=operation_type, module=module,
            description=description[:500], status='success',
        ))
        db.flush()
    except Exception:
        pass


logger = logging.getLogger(__name__)

# 审计日志中绝不出现在变更明细里的敏感字段关键词（小写匹配）
_SENSITIVE_FIELD_KEYWORDS = ('password', '密码', 'passwd', 'secret', 'token')
# 单个值在审计描述中的最大展示长度
_LOG_VALUE_MAX_LEN = 80


def _is_sensitive_log_key(key: str) -> bool:
    """判断字段键名是否为密码/令牌等敏感字段。"""
    low = str(key).lower()
    return any(word in low for word in _SENSITIVE_FIELD_KEYWORDS)


def _format_log_value(key: str, value: Any, max_len: int = _LOG_VALUE_MAX_LEN) -> str:
    """将字段值格式化为可读的审计文本（手机号脱敏并截断）。"""
    if value is None:
        return '（空）'
    if isinstance(value, datetime):
        text = value.strftime('%Y-%m-%d %H:%M:%S')
    elif isinstance(value, date):
        text = value.strftime('%Y-%m-%d')
    elif isinstance(value, bool):
        text = 'True' if value else 'False'
    elif isinstance(value, Decimal):
        text = format(value.normalize(), 'f')
    elif isinstance(value, (dict, list, tuple)):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    else:
        text = str(value)
    low_key = str(key).lower()
    compact_digits = text.strip().replace(' ', '').replace('-', '')
    if ('phone' in low_key or '电话' in str(key) or '手机' in str(key)) and compact_digits.isdigit() and len(compact_digits) >= 7:
        text = f"{compact_digits[:3]}****{compact_digits[-4:]}"
    if len(text) > max_len:
        text = text[:max_len - 1] + '…'
    return text


def _compare_log_value(value: Any) -> str:
    """生成用于比较值是否变化的规范化字符串（消除 Decimal/float 尾零差异）。"""
    if value is None:
        return '\x00__NONE__'
    if isinstance(value, bool):
        return f"bool:{value}"
    if isinstance(value, (int, float, Decimal)):
        try:
            return f"num:{format(Decimal(str(value)).normalize(), 'f')}"
        except ArithmeticError:
            return f"raw:{value}"
    if isinstance(value, datetime):
        return f"dt:{value.strftime('%Y-%m-%d %H:%M:%S.%f')}"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return f"str:{value}"


def build_change_diff(before: Optional[dict], after: Optional[dict],
                      labels: Optional[dict] = None) -> list[str]:
    """生成“字段名: 旧值 → 新值”变更明细列表（仅列出值发生变化的非敏感键）。

    Args:
        before: 变更前字段快照；为 None 表示新增。
        after: 变更后字段快照；为 None 表示删除或未提供。
        labels: 字段键名到中文展示名的映射。

    Returns:
        list[str]: 变更明细字符串列表。
    """
    label_map = labels or {}
    parts: list[str] = []
    if before is None and after is not None:
        for key, new_val in after.items():
            if _is_sensitive_log_key(key):
                continue
            if new_val is None or new_val == '' or new_val == []:
                continue
            label = label_map.get(key, str(key))
            parts.append(f"{label}: （空） → {_format_log_value(key, new_val)}")
        return parts
    if after is None and before is not None:
        for key, old_val in before.items():
            if _is_sensitive_log_key(key):
                continue
            if old_val is None or old_val == '':
                continue
            label = label_map.get(key, str(key))
            parts.append(f"{label}: {_format_log_value(key, old_val)} → （空）")
        return parts
    if before is None or after is None:
        return parts

    keys = list(after.keys()) + [k for k in before.keys() if k not in after]
    for key in keys:
        if _is_sensitive_log_key(key):
            continue
        old_val = before.get(key)
        new_val = after.get(key)
        if _compare_log_value(old_val) == _compare_log_value(new_val):
            continue
        label = label_map.get(key, str(key))
        parts.append(f"{label}: {_format_log_value(key, old_val)} → {_format_log_value(key, new_val)}")
    return parts


def log_change(db: Session, user_id: Optional[int], module: str, operation_type: str, summary: str,
               before: Optional[dict] = None, after: Optional[dict] = None,
               labels: Optional[dict] = None) -> None:
    """写入带“旧值 → 新值”变更明细的操作审计日志（随当前事务提交，不单独 commit）。

    安全约束：绝不记录密码/密码哈希/令牌等敏感字段；手机号做中间 4 位脱敏；
    单值与总描述长度受限（description 列上限 500 字符）；日志组装异常不影响主业务。

    Args:
        db: 数据库会话（由调用方提交事务）。
        user_id: 操作人用户 ID。
        module: 操作模块标识（如 customers、users、roles）。
        operation_type: 操作类型（CREATE/UPDATE/DELETE 等）。
        summary: 操作摘要文本。
        before: 变更前字段快照（可选）。
        after: 变更后字段快照（可选）。
        labels: 字段键名到中文名称的映射（可选）。
    """
    try:
        base_summary = (summary or '').strip() or f"{module} {operation_type}"
        diff_parts = build_change_diff(before, after, labels)
        full_desc = base_summary
        if diff_parts:
            full_desc = f"{base_summary}｜变更明细：" + "；".join(diff_parts)
        username = None
        if user_id is not None:
            username = db.query(User.username).filter(User.id == user_id).scalar()
        db.add(OperationLog(
            user_id=user_id,
            username=username,
            operation_type=operation_type,
            module=module,
            description=(full_desc[:500] or base_summary[:500] or '操作记录'),
            status='success',
        ))
    except (SQLAlchemyError, ValueError, TypeError, KeyError) as exc:
        # 仅记录异常类型与模块名，避免异常信息携带业务敏感值
        logger.warning("写入审计日志失败（module=%s, operation=%s）：%s",
                       module, operation_type, exc.__class__.__name__)
