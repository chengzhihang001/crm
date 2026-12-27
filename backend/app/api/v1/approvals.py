"""
统一审批路由：审批规则配置 / 审批单列表、创建、审批、驳回、撤销 / 超时升级 / 待办计数
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, num, d, get_me, get_uid, next_no, notify, log_change
from app.services.approval_flow import create_approval, decide, escalate_approvals
from app.models.customer_ext import ApprovalRule, Approval
from app.models.user import User

router = APIRouter()  # -> /approvals


def _uname(db, uid):
    if not uid:
        return ''
    u = db.query(User).filter(User.id == uid).first()
    return (u.real_name or u.username) if u else ''


def _rule_dict(r: ApprovalRule):
    return {
        "id": r.id, "name": r.name, "approval_type": r.approval_type,
        "condition_json": r.condition_json, "approver_type": r.approver_type,
        "approver_id": r.approver_id, "approver_role_id": r.approver_role_id,
        "timeout_hours": r.timeout_hours, "escalate_to_id": r.escalate_to_id,
        "sort_order": r.sort_order, "status": r.status, "remark": r.remark,
    }


def _approval_dict(db, a: Approval, me: User = None):
    can = bool(me and (me.is_superuser or a.handler_id == me.id or a.applicant_id == me.id))
    can_decide = bool(me and (me.is_superuser or a.handler_id == me.id) and a.status in ('pending', 'escalated'))
    return {
        "id": a.id, "approval_no": a.approval_no, "approval_type": a.approval_type,
        "biz_type": a.biz_type, "biz_id": a.biz_id, "title": a.title,
        "applicant_id": a.applicant_id, "applicant_name": _uname(db, a.applicant_id),
        "amount": num(a.amount), "content_json": a.content_json, "rule_id": a.rule_id,
        "status": a.status, "handler_id": a.handler_id, "handler_name": _uname(db, a.handler_id),
        "handled_at": d(a.handled_at), "opinion": a.opinion, "due_at": d(a.due_at),
        "created_at": d(a.created_at),
        "can_decide": can_decide,
        "can_cancel": bool(me and a.status in ('pending', 'escalated') and (me.is_superuser or a.applicant_id == me.id)),
    }


# ============================ 审批规则 ============================
@router.get("/rules", response_model=dict)
async def list_rules(approval_type: Optional[str] = None, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(ApprovalRule).filter(ApprovalRule.is_deleted == 0)
    if approval_type:
        q = q.filter(ApprovalRule.approval_type == approval_type)
    rows = q.order_by(ApprovalRule.approval_type, ApprovalRule.sort_order, ApprovalRule.id).all()
    return ok([_rule_dict(r) for r in rows])


@router.post("/rules", response_model=dict)
async def create_rule(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if not data.get('name') or not data.get('approval_type'):
        raise HTTPException(400, "规则名称和审批类型不能为空")
    r = ApprovalRule(
        name=data['name'], approval_type=data['approval_type'],
        condition_json=data.get('condition_json') or None,
        approver_type=data.get('approver_type') or 'direct_manager',
        approver_id=data.get('approver_id'), approver_role_id=data.get('approver_role_id'),
        timeout_hours=data.get('timeout_hours') or 24, escalate_to_id=data.get('escalate_to_id'),
        sort_order=data.get('sort_order', 0), status=data.get('status', 1), remark=data.get('remark'),
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return ok(_rule_dict(r), "规则已创建")


@router.put("/rules/{rule_id}", response_model=dict)
async def update_rule(rule_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(ApprovalRule).filter(ApprovalRule.id == rule_id, ApprovalRule.is_deleted == 0).first()
    if not r:
        raise HTTPException(404, "规则不存在")
    for k in ('name', 'approval_type', 'condition_json', 'approver_type', 'approver_id',
              'approver_role_id', 'timeout_hours', 'escalate_to_id', 'sort_order', 'status', 'remark'):
        if k in data:
            setattr(r, k, data[k])
    db.commit()
    return ok(_rule_dict(r), "更新成功")


@router.delete("/rules/{rule_id}", response_model=dict)
async def delete_rule(rule_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(ApprovalRule).filter(ApprovalRule.id == rule_id, ApprovalRule.is_deleted == 0).first()
    if not r:
        raise HTTPException(404, "规则不存在")
    r.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


# ============================ 审批单 ============================
@router.get("", response_model=dict)
async def list_approvals(status: Optional[str] = Query(None), approval_type: Optional[str] = Query(None),
                         mine: Optional[int] = Query(None, description="1=我提交的 2=待我审批"),
                         page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=1000),
                         db: Session = Depends(get_db), me: User = Depends(get_me)):
    escalate_approvals(db)
    db.commit()
    q = db.query(Approval).filter(Approval.is_deleted == 0)
    if status:
        if status == 'todo':
            q = q.filter(Approval.status.in_(['pending', 'escalated']))
        else:
            q = q.filter(Approval.status == status)
    if approval_type:
        q = q.filter(Approval.approval_type == approval_type)
    if mine == 1:
        q = q.filter(Approval.applicant_id == me.id)
    elif mine == 2:
        q = q.filter(Approval.status.in_(['pending', 'escalated']))
        if not me.is_superuser:
            q = q.filter(Approval.handler_id == me.id)
    total = q.count()
    rows = q.order_by(Approval.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ok({"items": [_approval_dict(db, a, me) for a in rows], "total": total, "page": page,
               "page_size": page_size, "total_pages": (total + page_size - 1) // page_size})


@router.get("/pending-count", response_model=dict)
async def pending_count(db: Session = Depends(get_db), me: User = Depends(get_me)):
    escalate_approvals(db)
    db.commit()
    q = db.query(Approval).filter(Approval.status.in_(['pending', 'escalated']), Approval.is_deleted == 0)
    if not me.is_superuser:
        q = q.filter(Approval.handler_id == me.id)
    return ok({"count": q.count()})


@router.post("", response_model=dict)
async def create_manual_approval(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    """手工发起审批（也可由合同/付款/费用/新建客户等业务自动发起）"""
    if not data.get('title') or not data.get('approval_type'):
        raise HTTPException(400, "标题和审批类型不能为空")
    ap = create_approval(
        db, data['approval_type'], data.get('biz_type') or data['approval_type'],
        data.get('biz_id'), data['title'], amount=data.get('amount'),
        content_json=data.get('content_json'), applicant=me,
        approval_no=next_no(db, 'approval'), auto_approve_if_no_rule=bool(data.get('auto_approve', False)),
    )
    log_change(
        db, me.id, 'approvals', 'CREATE',
        f"发起审批 {ap.approval_no}（{ap.title}），当前状态 {ap.status}",
        before=None, after={'status': ap.status, 'approval_type': ap.approval_type, 'amount': num(ap.amount)},
        labels={'status': '审批状态', 'approval_type': '审批类型', 'amount': '金额'},
    )
    db.commit()
    db.refresh(ap)
    return ok(_approval_dict(db, ap, me), "已发起审批")


@router.post("/{approval_id}/approve", response_model=dict)
async def approve(approval_id: int, data: dict = Body(default={}), db: Session = Depends(get_db), me: User = Depends(get_me)):
    ap = db.query(Approval).filter(Approval.id == approval_id, Approval.is_deleted == 0).first()
    if not ap:
        raise HTTPException(404, "审批单不存在")
    if ap.status not in ('pending', 'escalated'):
        raise HTTPException(400, "该审批单已处理")
    if not me.is_superuser and ap.handler_id != me.id:
        raise HTTPException(403, "只有当前审批人可审批")
    old_status = ap.status
    decide(db, ap, True, data.get('opinion') or '同意', me)
    log_change(
        db, me.id, 'approvals', 'UPDATE',
        f"审批通过 {ap.approval_no}（{ap.title}），意见：{ap.opinion}",
        before={'status': old_status}, after={'status': ap.status, 'opinion': ap.opinion},
        labels={'status': '审批状态', 'opinion': '审批意见'},
    )
    db.commit()
    return ok(_approval_dict(db, ap, me), "审批通过")


@router.post("/{approval_id}/reject", response_model=dict)
async def reject(approval_id: int, data: dict = Body(default={}), db: Session = Depends(get_db), me: User = Depends(get_me)):
    ap = db.query(Approval).filter(Approval.id == approval_id, Approval.is_deleted == 0).first()
    if not ap:
        raise HTTPException(404, "审批单不存在")
    if ap.status not in ('pending', 'escalated'):
        raise HTTPException(400, "该审批单已处理")
    if not me.is_superuser and ap.handler_id != me.id:
        raise HTTPException(403, "只有当前审批人可审批")
    if not (data.get('opinion') or '').strip():
        raise HTTPException(400, "驳回请填写审批意见")
    old_status = ap.status
    decide(db, ap, False, data.get('opinion'), me)
    log_change(
        db, me.id, 'approvals', 'UPDATE',
        f"审批驳回 {ap.approval_no}（{ap.title}），意见：{ap.opinion}",
        before={'status': old_status}, after={'status': ap.status, 'opinion': ap.opinion},
        labels={'status': '审批状态', 'opinion': '审批意见'},
    )
    db.commit()
    return ok(_approval_dict(db, ap, me), "已驳回")


@router.post("/{approval_id}/cancel", response_model=dict)
async def cancel(approval_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    ap = db.query(Approval).filter(Approval.id == approval_id, Approval.is_deleted == 0).first()
    if not ap:
        raise HTTPException(404, "审批单不存在")
    if ap.status not in ('pending', 'escalated'):
        raise HTTPException(400, "该审批单已处理")
    if not me.is_superuser and ap.applicant_id != me.id:
        raise HTTPException(403, "只有申请人可撤销")
    ap.status = 'cancelled'
    ap.handled_at = datetime.now()
    ap.opinion = '申请人撤销'
    db.commit()
    return ok(_approval_dict(db, ap, me), "已撤销")
