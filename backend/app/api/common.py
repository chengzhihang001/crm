"""
API 公共工具：当前用户、统一响应、自动编号、数据范围、站内通知/提醒、操作日志
（主表定稿新增模块共用）
"""
from datetime import datetime, timedelta
from decimal import Decimal
from fastapi import Depends, HTTPException, status
from sqlalchemy import or_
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
    """从 token 取当前用户ID"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效的令牌")
    return int(payload.get("sub"))


def get_me(db: Session = Depends(get_db), uid: int = Depends(get_uid)) -> User:
    user = db.query(User).filter(User.id == uid, User.is_deleted == 0).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在")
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
    """自动编号：前缀 + YYYYMMDD + '-' + 流水号（前缀从字典 code_prefix 取，可后台改）"""
    p = db.query(DictItem).filter(
        DictItem.dict_type == 'code_prefix', DictItem.code == seq_key,
        DictItem.is_deleted == 0, DictItem.status == 1
    ).first()
    prefix = p.label if p else DEFAULT_PREFIX.get(seq_key, seq_key[:2].upper())
    period = datetime.now().strftime('%Y%m%d')
    seq = db.query(CodeSequence).filter(
        CodeSequence.seq_key == seq_key, CodeSequence.period_key == period
    ).first()
    if not seq:
        seq = CodeSequence(seq_key=seq_key, prefix=prefix, period_key=period,
                           current_value=0, pad_width=3)
        db.add(seq)
    seq.current_value = int(seq.current_value or 0) + 1
    seq.prefix = prefix
    db.flush()
    return f"{prefix}{period}-{seq.current_value:0{seq.pad_width or 3}d}"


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
