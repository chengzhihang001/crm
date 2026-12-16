"""
统一审批流：规则匹配 → 生成审批单 → 审批/驳回并回写业务状态 → 超时自动升级
"""
from datetime import datetime, timedelta
from decimal import Decimal
from sqlalchemy.orm import Session

from app.models.customer_ext import ApprovalRule, Approval
from app.models.user import User, Role, user_roles
from app.models.basedata import Department
from app.models.opportunity import Contract
from app.models.finance_ext import Payout, Expense


def _admin_id(db: Session):
    u = db.query(User).filter(User.is_superuser == 1, User.is_deleted == 0).order_by(User.id).first()
    return u.id if u else None


def _applicant_manager(db: Session, applicant: User):
    if applicant and applicant.dept_id:
        dept = db.query(Department).filter(Department.id == applicant.dept_id).first()
        if dept and dept.leader_id:
            return dept.leader_id
    return _admin_id(db)


def resolve_approver(db: Session, rule: ApprovalRule, applicant: User):
    if rule.approver_type == 'specific' and rule.approver_id:
        return rule.approver_id
    if rule.approver_type == 'role' and rule.approver_role_id:
        row = db.execute(
            user_roles.select().where(user_roles.c.role_id == rule.approver_role_id)
        ).first()
        if row:
            return row[0]
        return _admin_id(db)
    if rule.approver_type == 'boss':
        return _admin_id(db)
    # direct_manager
    return _applicant_manager(db, applicant)


def _condition_match(rule: ApprovalRule, amount, context: dict) -> bool:
    cond = rule.condition_json or {}
    if not isinstance(cond, dict):
        return True
    ctx = context or {}
    for k, v in cond.items():
        if k == 'amount_gt' and not (amount is not None and Decimal(str(amount)) > Decimal(str(v))):
            return False
        if k == 'amount_gte' and not (amount is not None and Decimal(str(amount)) >= Decimal(str(v))):
            return False
        if k == 'amount_lte' and not (amount is not None and Decimal(str(amount)) <= Decimal(str(v))):
            return False
        if k == 'below_standard' and bool(ctx.get('below_standard')) != bool(v):
            return False
        if k == 'contract_kind' and ctx.get('contract_kind') != v:
            return False
        if k == 'payment_kind' and ctx.get('payment_kind') != v:
            return False
    return True


def match_rule(db: Session, approval_type: str, amount, context: dict = None):
    rules = db.query(ApprovalRule).filter(
        ApprovalRule.approval_type == approval_type, ApprovalRule.is_deleted == 0, ApprovalRule.status == 1
    ).order_by(ApprovalRule.sort_order.asc(), ApprovalRule.id.asc()).all()
    for r in rules:
        if _condition_match(r, amount, context):
            return r
    return None


def create_approval(db: Session, approval_type: str, biz_type: str, biz_id, title: str,
                    amount=None, content_json: dict = None, applicant: User = None,
                    context: dict = None, auto_approve_if_no_rule: bool = True, approval_no: str = None):
    """返回 Approval；无匹配规则且允许自动通过时 status='approved'（无需审批）"""
    rule = match_rule(db, approval_type, amount, context)
    app_no = approval_no or f"SP{datetime.now().strftime('%Y%m%d%H%M%S')}{db.query(Approval).count() + 1:03d}"
    ap = Approval(
        approval_no=app_no, approval_type=approval_type, biz_type=biz_type, biz_id=biz_id,
        title=title, applicant_id=applicant.id if applicant else None,
        amount=Decimal(str(amount)) if amount is not None else None,
        content_json=content_json, rule_id=rule.id if rule else None,
    )
    if not rule:
        if auto_approve_if_no_rule:
            ap.status = 'approved'
            ap.handler_id = applicant.id if applicant else None
            ap.handled_at = datetime.now()
            ap.opinion = '无匹配审批规则，系统自动通过'
        else:
            ap.status = 'pending'
            ap.handler_id = _admin_id(db)
            ap.due_at = datetime.now() + timedelta(hours=24)
        db.add(ap)
        db.flush()
        return ap
    handler = resolve_approver(db, rule, applicant)
    ap.status = 'pending'
    ap.handler_id = handler
    ap.due_at = datetime.now() + timedelta(hours=int(rule.timeout_hours or 24))
    db.add(ap)
    db.flush()
    if handler:
        from app.api.common import notify
        notify(db, handler, 'approval', f"待审批：{title}",
               f"{applicant.real_name if applicant and applicant.real_name else ''} 提交了{title}，请及时处理。",
               'approval', ap.id)
    return ap


def apply_approval_result(db: Session, ap: Approval, approved: bool):
    """审批结果回写业务单据"""
    if ap.biz_type == 'contract' and ap.biz_id:
        ct = db.query(Contract).filter(Contract.id == ap.biz_id).first()
        if ct:
            ct.approval_status = 'approved' if approved else 'rejected'
            if approved and ct.status in ('draft', 'pending'):
                ct.status = 'active'
            elif not approved and ct.status == 'pending':
                ct.status = 'draft'
    elif ap.biz_type == 'payout' and ap.biz_id:
        po = db.query(Payout).filter(Payout.id == ap.biz_id).first()
        if po:
            po.status = 'approved' if approved else 'cancelled'
    elif ap.biz_type == 'expense' and ap.biz_id:
        ex = db.query(Expense).filter(Expense.id == ap.biz_id).first()
        if ex:
            ex.status = 'approved' if approved else 'cancelled'
    elif ap.biz_type == 'customer' and ap.biz_id:
        pass
    db.flush()


def decide(db: Session, ap: Approval, approve: bool, opinion: str, user: User):
    ap.status = 'approved' if approve else 'rejected'
    ap.handler_id = user.id
    ap.handled_at = datetime.now()
    ap.opinion = opinion or ('同意' if approve else '驳回')
    apply_approval_result(db, ap, approve)
    from app.api.common import notify
    if ap.applicant_id:
        notify(db, ap.applicant_id, 'approval',
               f"审批{'通过' if approve else '驳回'}：{ap.title}",
               f"审批意见：{ap.opinion}", 'approval', ap.id)
    db.flush()
    return ap


def escalate_approvals(db: Session):
    """待审批超过 due_at 自动升级给升级审批人（规则配置的 escalate_to_id 或超级管理员）"""
    now = datetime.now()
    rows = db.query(Approval).filter(
        Approval.status == 'pending', Approval.is_deleted == 0,
        Approval.due_at.isnot(None), Approval.due_at < now
    ).all()
    changed = []
    for ap in rows:
        target = None
        if ap.rule_id:
            rule = db.query(ApprovalRule).filter(ApprovalRule.id == ap.rule_id).first()
            if rule and rule.escalate_to_id:
                target = rule.escalate_to_id
        if not target:
            target = _admin_id(db)
        if target == ap.handler_id:
            continue
        ap.status = 'escalated'
        ap.handler_id = target
        from app.api.common import notify
        if target:
            notify(db, target, 'approval', f"审批超时已升级：{ap.title}",
                   "原审批人超时未处理，系统自动升级给你。", 'approval', ap.id)
        changed.append(ap.id)
    if changed:
        db.flush()
    return len(changed)
