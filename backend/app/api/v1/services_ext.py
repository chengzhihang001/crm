"""
服务单扩展路由：参与人 / 节点执行（完成条件校验、重开、周期任务生成）/ 节点日志 / 毛利核算
"""
from datetime import datetime, timedelta, date
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, num, d, parse_dt, parse_date, get_me, get_uid, notify, log_op, ensure_in_scope
from app.models.service import Service, ServiceStage
from app.models.delivery import ServiceMember, ServiceStageLog
from app.models.customer_ext import Attachment
from app.models.payment import Payment, PaymentPlan
from app.models.finance_ext import PaymentAllocation, Payout, Expense
from app.models.case import Case, CaseNote
from app.models.user import User
from app.models.customer import Customer

router = APIRouter()  # -> /services


def _name(db, uid):
    if not uid:
        return ''
    u = db.query(User).filter(User.id == uid).first()
    return (u.real_name or u.username) if u else ''


def _uid_user(db, uid):
    return db.query(User).filter(User.id == uid).first()


def _get_service(db, sid, user=None):
    s = db.query(Service).filter(Service.id == sid, Service.is_deleted == 0).first()
    if not s:
        raise HTTPException(404, "服务单不存在")
    if user is not None:
        ensure_in_scope(db, user, 'service', s, '服务单')
    return s


def _stage_dict(db, st):
    return {
        "id": st.id, "service_id": st.service_id, "name": st.name, "sort_order": st.sort_order,
        "status": st.status, "start_date": d(st.start_date), "end_date": d(st.end_date),
        "description": st.description, "stage_note": st.stage_note,
        "completed_by": st.completed_by, "completed_by_name": _name(db, st.completed_by),
        "completed_at": d(st.completed_at), "template_stage_id": st.template_stage_id,
        "parent_stage_id": st.parent_stage_id, "is_required": st.is_required,
        "estimated_days": st.estimated_days, "repeat_cycle": st.repeat_cycle,
        "repeat_days": st.repeat_days, "cycle_start_date": d(st.cycle_start_date),
        "period_label": st.period_label, "require_attachments": st.require_attachments,
        "require_fields": st.require_fields, "remind_before_days": st.remind_before_days,
        "legal_deadline_days": st.legal_deadline_days, "deadline_at": d(st.deadline_at),
    }


def _log(db, stage, action, user_id, content=None):
    db.add(ServiceStageLog(stage_id=stage.id, service_id=stage.service_id, action=action,
                           operator_id=user_id, content=content))


def _refresh_progress(db: Session, service: Service) -> None:
    """按有效（叶子）服务节点完成情况重算服务单进度并 flush（随主事务提交）。

    计算口径：剔除仅作周期模板的父节点（repeat_cycle != 'none' 且无父节点），
    进度 = 已完成节点数 / 有效节点总数 × 100 取整；无有效节点时保留手工 progress 不归零。
    若所有必填有效节点均已完成且服务未完结/未取消，则同步将服务状态置为 completed。

    Args:
        db: 数据库会话。
        service: 待重算进度的服务单 ORM 对象。
    """
    stages = db.query(ServiceStage).filter(ServiceStage.service_id == service.id).all()
    leaves = [s for s in stages if s.repeat_cycle == 'none' or s.parent_stage_id is not None]
    if leaves:
        done = sum(1 for s in leaves if s.status == 'completed')
        service.progress = int(done * 100 / len(leaves))
    # 所有必填节点完成 → 服务完成
    required = [s for s in leaves if s.is_required]
    if required and all(s.status == 'completed' for s in required) and service.status not in ('completed', 'cancelled'):
        service.status = 'completed'
    db.flush()


# ============================ 参与人 ============================
@router.get("/{service_id}/members", response_model=dict)
async def list_members(service_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    _get_service(db, service_id, _uid_user(db, uid))
    rows = db.query(ServiceMember).filter(ServiceMember.service_id == service_id,
                                          ServiceMember.is_deleted == 0).order_by(ServiceMember.id).all()
    return ok([{"id": m.id, "user_id": m.user_id, "user_name": _name(db, m.user_id),
                "member_role": m.member_role, "remark": m.remark, "joined_at": d(m.joined_at)}
               for m in rows])


@router.post("/{service_id}/members", response_model=dict)
async def add_member(service_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    s = _get_service(db, service_id, me)
    user_id = data.get('user_id')
    if not user_id:
        raise HTTPException(400, "请选择参与人")
    if not db.query(User).filter(User.id == user_id, User.is_deleted == 0).first():
        raise HTTPException(404, "用户不存在")
    exist = db.query(ServiceMember).filter(ServiceMember.service_id == service_id,
                                           ServiceMember.user_id == user_id).first()
    if exist and exist.is_deleted == 0:
        exist.member_role = data.get('member_role') or exist.member_role
        db.commit()
        return ok({"id": exist.id}, "成员已存在，已更新角色")
    if exist:
        exist.is_deleted = 0
        exist.member_role = data.get('member_role') or 'member'
        exist.remark = data.get('remark')
        db.commit()
        return ok({"id": exist.id}, "已加入")
    m = ServiceMember(service_id=service_id, user_id=user_id, member_role=data.get('member_role') or 'member',
                      remark=data.get('remark'), created_by=me.id)
    db.add(m)
    db.flush()
    notify(db, user_id, 'system', f"你被加入服务单：{s.name}",
           f"角色：{m.member_role}", 'service', service_id)
    db.commit()
    db.refresh(m)
    return ok({"id": m.id}, "添加成功")


@router.delete("/members/{member_id}", response_model=dict)
async def remove_member(member_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    m = db.query(ServiceMember).filter(ServiceMember.id == member_id, ServiceMember.is_deleted == 0).first()
    if not m:
        raise HTTPException(404, "成员不存在")
    ensure_in_scope(db, me, 'service', db.query(Service).filter(Service.id == m.service_id).first(), '服务单')
    m.is_deleted = 1
    db.commit()
    return ok(None, "已移除")


# ============================ 节点 ============================
@router.get("/{service_id}/stages", response_model=dict)
async def list_stages(service_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    s = _get_service(db, service_id, _uid_user(db, uid))
    rows = db.query(ServiceStage).filter(ServiceStage.service_id == service_id) \
        .order_by(ServiceStage.sort_order, ServiceStage.id).all()
    logs = db.query(ServiceStageLog).filter(ServiceStageLog.service_id == service_id) \
        .order_by(ServiceStageLog.id.desc()).limit(100).all()
    return ok({
        "service": {"id": s.id, "service_no": s.service_no, "name": s.name, "type": s.type,
                    "status": s.status, "progress": s.progress, "cost": num(s.cost),
                    "paid_amount": num(s.paid_amount), "customer_id": s.customer_id,
                    "customer_name": (db.query(Customer).filter(Customer.id == s.customer_id).first().name
                                      if s.customer_id else None),
                    "business_line_id": s.business_line_id, "legal_entity_id": s.legal_entity_id,
                    "template_id": s.template_id, "template_version": s.template_version,
                    "start_date": d(s.start_date), "end_date": d(s.end_date),
                    "description": s.description, "owner_id": s.owner_id,
                    "owner_name": _name(db, s.owner_id), "extra_json": s.extra_json},
        "stages": [_stage_dict(db, x) for x in rows],
        "logs": [{"id": l.id, "stage_id": l.stage_id, "action": l.action,
                  "operator_name": _name(db, l.operator_id), "content": l.content,
                  "created_at": d(l.created_at)} for l in logs],
    })


@router.post("/{service_id}/stages", response_model=dict)
async def add_stage(service_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    s = _get_service(db, service_id, me)
    if not data.get('name'):
        raise HTTPException(400, "节点名称不能为空")
    max_order = db.query(func.max(ServiceStage.sort_order)).filter(ServiceStage.service_id == service_id).scalar() or 0
    st = ServiceStage(
        service_id=service_id, name=data['name'], sort_order=data.get('sort_order', int(max_order) + 1),
        status='pending', description=data.get('description'), stage_note=data.get('stage_note'),
        is_required=data.get('is_required', 1), estimated_days=data.get('estimated_days'),
        repeat_cycle=data.get('repeat_cycle') or 'none', repeat_days=data.get('repeat_days'),
        cycle_start_date=parse_date(data.get('cycle_start_date')),
        require_attachments=data.get('require_attachments', 0),
        require_fields=data.get('require_fields'),
        remind_before_days=data.get('remind_before_days'),
        legal_deadline_days=data.get('legal_deadline_days'),
        deadline_at=parse_dt(data.get('deadline_at')),
    )
    db.add(st)
    db.flush()
    _log(db, st, 'created', me.id, '手动新增节点')
    _refresh_progress(db, s)
    db.commit()
    db.refresh(st)
    return ok(_stage_dict(db, st), "节点已添加")


@router.post("/{service_id}/stages/{stage_id}/complete", response_model=dict)
async def complete_stage(service_id: int, stage_id: int, data: dict = Body(default={}),
                         db: Session = Depends(get_db), me: User = Depends(get_me)):
    s = _get_service(db, service_id, me)
    st = db.query(ServiceStage).filter(ServiceStage.id == stage_id, ServiceStage.service_id == service_id).first()
    if not st:
        raise HTTPException(404, "节点不存在")
    if st.status == 'completed':
        raise HTTPException(400, "节点已完成")
    # 完成条件 1：必传附件
    if st.require_attachments:
        cnt = db.query(Attachment).filter(Attachment.entity_type == 'service_stage',
                                          Attachment.entity_id == st.id, Attachment.is_deleted == 0).count()
        if cnt == 0:
            raise HTTPException(400, "该节点要求至少上传 1 个附件后才能完成")
    # 完成条件 2：必填字段（服务单 extra_json）
    if st.require_fields:
        fields = st.require_fields if isinstance(st.require_fields, list) else []
        extra = s.extra_json or {}
        missing = [f for f in fields if not str(extra.get(f, '') or '').strip()]
        if missing:
            raise HTTPException(400, f"请先填写必填字段：{', '.join(missing)}")
    st.status = 'completed'
    st.completed_by = me.id
    st.completed_at = datetime.now()
    st.end_date = date.today()
    if not st.start_date:
        st.start_date = date.today()
    _log(db, st, 'completed', me.id, data.get('content') or data.get('note') or '完成节点')
    _refresh_progress(db, s)
    db.commit()
    return ok(_stage_dict(db, st), "节点已完成")


@router.post("/{service_id}/stages/{stage_id}/reopen", response_model=dict)
async def reopen_stage(service_id: int, stage_id: int, data: dict = Body(default={}),
                       db: Session = Depends(get_db), me: User = Depends(get_me)):
    s = _get_service(db, service_id, me)
    st = db.query(ServiceStage).filter(ServiceStage.id == stage_id, ServiceStage.service_id == service_id).first()
    if not st:
        raise HTTPException(404, "节点不存在")
    if st.status != 'completed':
        raise HTTPException(400, "节点未完成，无需重开")
    db.add(ServiceStageLog(stage_id=st.id, service_id=st.service_id, action='reopened',
                           operator_id=me.id, content=data.get('content') or '重开节点'))
    # 重开时保留原完成记录在日志里（不改已完成节点快照与其他节点）
    st.status = 'processing'
    st.completed_by = None
    st.completed_at = None
    if s.status == 'completed':
        s.status = 'processing'
    _refresh_progress(db, s)
    db.commit()
    return ok(_stage_dict(db, st), "节点已重开")


def _add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    day = min(d.day, [31, 29 if (y % 4 == 0 and y % 100 != 0) or y % 400 == 0 else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(y, m, day)


@router.post("/{service_id}/stages/generate-cycle", response_model=dict)
async def generate_cycle_tasks(service_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    """为带重复周期的节点（如月度记账/季度申报）生成下一期任务"""
    s = _get_service(db, service_id, me)
    parents = db.query(ServiceStage).filter(
        ServiceStage.service_id == service_id, ServiceStage.parent_stage_id.is_(None),
        ServiceStage.repeat_cycle != 'none'
    ).order_by(ServiceStage.sort_order, ServiceStage.id).all()
    created = []
    for p in parents:
        children = db.query(ServiceStage).filter(ServiceStage.parent_stage_id == p.id) \
            .order_by(ServiceStage.id).all()
        n = len(children)
        anchor = p.cycle_start_date or p.start_date or s.start_date or date.today()
        cycle = p.repeat_cycle or 'monthly'
        if cycle == 'monthly':
            start = _add_months(anchor, n)
            label = start.strftime('%Y-%m')
            days = p.estimated_days or 31
        elif cycle == 'quarterly':
            months = 3 * n
            start = _add_months(date(anchor.year, ((anchor.month - 1) // 3) * 3 + 1, 1), months)
            q = (start.month - 1) // 3 + 1
            label = f"{start.year}-Q{q}"
            days = p.estimated_days or 90
        elif cycle == 'yearly':
            start = date(anchor.year + n, anchor.month, min(anchor.day, 28))
            label = str(start.year)
            days = p.estimated_days or 365
        else:  # custom
            step = p.repeat_days or 30
            start = anchor + timedelta(days=step * n)
            label = f"第{n + 1}期"
            days = step
        if any(c.period_label == label for c in children):
            continue
        deadline = datetime.combine(start + timedelta(days=days), datetime.min.time())
        ch = ServiceStage(
            service_id=service_id, name=p.name, sort_order=p.sort_order, status='pending',
            start_date=start, description=p.description, stage_note=p.stage_note,
            template_stage_id=p.template_stage_id, parent_stage_id=p.id,
            is_required=p.is_required, estimated_days=p.estimated_days,
            repeat_cycle='none', cycle_start_date=p.cycle_start_date,
            period_label=label, require_attachments=p.require_attachments,
            require_fields=p.require_fields, remind_before_days=p.remind_before_days,
            legal_deadline_days=p.legal_deadline_days, deadline_at=deadline,
        )
        db.add(ch)
        db.flush()
        _log(db, ch, 'created', me.id, f"生成周期任务 {label}")
        if p.remind_before_days:
            from app.api.common import add_reminder
            add_reminder(db, s.owner_id, 'service_stage', f"服务单 {s.service_no} {p.name}（{label}）即将到期",
                         deadline - timedelta(days=int(p.remind_before_days)), 'service', service_id,
                         s.customer_id, f"预计截止 {deadline.strftime('%Y-%m-%d')}")
        created.append({"id": ch.id, "name": ch.name, "period_label": label,
                        "start_date": d(ch.start_date), "deadline_at": d(ch.deadline_at)})
    if created:
        _refresh_progress(db, s)
    db.commit()
    return ok({"created": created}, f"已生成 {len(created)} 条周期任务" if created else "暂无新的周期任务")


# ============================ 服务单毛利 ============================
@router.get("/{service_id}/profit", response_model=dict)
async def service_profit(service_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    s = _get_service(db, service_id, _uid_user(db, uid))
    alloc_rows = db.query(PaymentAllocation).filter(
        PaymentAllocation.biz_type == 'service', PaymentAllocation.biz_id == service_id,
        PaymentAllocation.is_deleted == 0).all()
    alloc_sum = sum(float(a.amount or 0) for a in alloc_rows)
    alloc_payment_ids = {a.payment_id for a in alloc_rows}
    pay_q = db.query(Payment).filter(Payment.service_id == service_id, Payment.is_deleted == 0)
    pay_sum = sum(float(p.amount or 0) for p in pay_q.all() if p.id not in alloc_payment_ids)
    received = alloc_sum + pay_sum
    payouts = db.query(Payout).filter(Payout.service_id == service_id, Payout.is_deleted == 0,
                                      Payout.status != 'cancelled').all()
    expenses = db.query(Expense).filter(Expense.service_id == service_id, Expense.is_deleted == 0,
                                        Expense.status != 'cancelled').all()
    payout_sum = sum(float(x.amount or 0) for x in payouts)
    expense_sum = sum(float(x.amount or 0) for x in expenses)
    return ok({
        "service_id": s.id, "service_no": s.service_no, "name": s.name,
        "cost": num(s.cost), "received": round(received, 2),
        "payouts": round(payout_sum, 2), "expenses": round(expense_sum, 2),
        "gross_profit": round(received - payout_sum - expense_sum, 2),
        "payout_items": [{"id": x.id, "payout_no": x.payout_no, "amount": num(x.amount),
                          "date": d(x.payout_date), "reason": x.reason, "status": x.status} for x in payouts],
        "expense_items": [{"id": x.id, "expense_no": x.expense_no, "title": x.title,
                           "amount": num(x.amount), "type": x.expense_type,
                           "date": d(x.expense_date), "status": x.status} for x in expenses],
    })


@router.put("/{service_id}/extra", response_model=dict)
async def update_service_extra(service_id: int, data: dict = Body(...), db: Session = Depends(get_db),
                               me: User = Depends(get_me)):
    s = _get_service(db, service_id, me)
    for k in ('business_line_id', 'legal_entity_id', 'contract_id', 'owner_id', 'status'):
        if k in data:
            setattr(s, k, data[k])
    if 'extra_json' in data:
        s.extra_json = data['extra_json']
    s.updated_by = me.id
    s.updated_at = datetime.now()
    db.commit()
    return ok({"id": s.id}, "更新成功")
