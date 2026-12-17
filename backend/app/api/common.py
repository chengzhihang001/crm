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
