"""
收款扩展路由：收退款登记（退款负数单必挂原单）、核销明细（拆分到合同/服务单/案件/回款计划）、
回款计划列表与统计。
"""
from datetime import datetime, date
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, num, d, parse_dt, parse_date, get_me, get_uid, next_no, notify, log_op, log_change, ensure_in_scope, scope_user_ids, entity_in_scope
from app.services.commissions import apply_commission_for_payment
from app.models.payment import Payment, PaymentPlan
from app.models.customer import Customer
from app.models.opportunity import Contract
from app.models.service import Service
from app.models.case import Case
from app.models.finance_ext import PaymentAllocation
from app.models.user import User

router = APIRouter()  # -> /payments


def _biz_name(db, biz_type, biz_id):
    if biz_type == 'contract':
        x = db.query(Contract).filter(Contract.id == biz_id).first()
        return x.name if x else f"合同#{biz_id}"
    if biz_type == 'service':
        x = db.query(Service).filter(Service.id == biz_id).first()
        return x.name if x else f"服务单#{biz_id}"
    if biz_type == 'case':
        x = db.query(Case).filter(Case.id == biz_id).first()
        return (x.debtor_name or x.customer_name or f"案件#{biz_id}") if x else f"案件#{biz_id}"
    if biz_type == 'plan':
        x = db.query(PaymentPlan).filter(PaymentPlan.id == biz_id).first()
        return x.stage_name if x else f"回款计划#{biz_id}"
    return f"{biz_type}#{biz_id}"


def recalc_plan(db: Session, plan_id):
    if not plan_id:
        return
    plan = db.query(PaymentPlan).filter(PaymentPlan.id == plan_id).first()
    if not plan:
        return
    total = db.query(func.coalesce(func.sum(PaymentAllocation.amount), 0)).filter(
        PaymentAllocation.plan_id == plan_id, PaymentAllocation.is_deleted == 0
    ).scalar()
    paid = Decimal(str(total or 0))
    plan.paid_amount = paid
    plan.actual_amount = paid
    if paid <= 0:
        plan.status = 'overdue' if plan.planned_date and plan.planned_date.date() < date.today() else 'pending'
    elif paid >= Decimal(str(plan.planned_amount or 0)):
        plan.status = 'received'
    else:
        plan.status = 'pending'
    db.flush()


def recalc_service_paid(db: Session, service_id):
    if not service_id:
        return
    s = db.query(Service).filter(Service.id == service_id).first()
    if not s:
        return
    alloc_sum = Decimal(str(db.query(func.coalesce(func.sum(PaymentAllocation.amount), 0)).filter(
        PaymentAllocation.biz_type == 'service', PaymentAllocation.biz_id == service_id,
        PaymentAllocation.is_deleted == 0).scalar() or 0))
    alloc_pids = {a.payment_id for a in db.query(PaymentAllocation.payment_id).filter(
        PaymentAllocation.biz_type == 'service', PaymentAllocation.biz_id == service_id,
        PaymentAllocation.is_deleted == 0).all()}
    direct = Decimal('0')
    for p in db.query(Payment).filter(Payment.service_id == service_id, Payment.is_deleted == 0).all():
        if p.id not in alloc_pids:
            direct += Decimal(str(p.amount or 0))
    s.paid_amount = alloc_sum + direct
    db.flush()


def _alloc_dict(db, a):
    return {
        "id": a.id, "payment_id": a.payment_id, "biz_type": a.biz_type, "biz_id": a.biz_id,
        "biz_name": _biz_name(db, a.biz_type, a.biz_id), "plan_id": a.plan_id,
        "amount": num(a.amount), "remark": a.remark, "created_at": d(a.created_at),
    }


def _payment_dict(db, p):
    cust = db.query(Customer).filter(Customer.id == p.customer_id).first()
    ct = db.query(Contract).filter(Contract.id == p.contract_id).first() if p.contract_id else None
    sv = db.query(Service).filter(Service.id == p.service_id).first() if p.service_id else None
    return {
        "id": p.id, "payment_no": p.payment_no, "customer_id": p.customer_id,
        "customer_name": cust.name if cust else '',
        "contract_id": p.contract_id, "contract_name": ct.name if ct else None,
        "service_id": p.service_id, "service_name": sv.name if sv else None,
        "payment_date": d(p.payment_date), "payment_type": p.payment_type,
        "payment_kind": p.payment_kind, "amount": num(p.amount),
        "payment_method": p.payment_method, "transaction_no": p.transaction_no,
        "legal_entity_id": p.legal_entity_id, "original_payment_id": p.original_payment_id,
        "reconciliation_status": p.reconciliation_status, "remark": p.remark,
        "created_at": d(p.created_at),
    }


def _check_biz_scope(db, me, biz_type, biz_id, label='核销对象'):
    """核销/回款对象的数据范围校验"""
    if not biz_id:
        raise HTTPException(400, "核销对象不能为空")
    mapping = {'contract': (Contract, 'contract', '合同'), 'service': (Service, 'service', '服务单'),
               'case': (Case, 'case', '案件'), 'plan': (PaymentPlan, 'payment_plan', '回款计划')}
    if biz_type not in mapping:
        raise HTTPException(400, "核销对象类型无效")
    model, entity, name = mapping[biz_type]
    obj = db.query(model).filter(model.id == int(biz_id)).first()
    if not obj:
        raise HTTPException(404, f"{name}不存在")
    ensure_in_scope(db, me, entity, obj, name)
    return obj


@router.post("/record", response_model=dict)
async def record_payment(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    """登记收款（可同时核销到多个合同/服务单/案件/回款计划期次；核销不完的作为预收款）"""
    customer_id = data.get('customer_id')
    if not customer_id:
        raise HTTPException(400, "必须选择客户")
    customer = db.query(Customer).filter(Customer.id == customer_id, Customer.is_deleted == 0).first()
    if not customer:
        raise HTTPException(404, "客户不存在")
    ensure_in_scope(db, me, 'customer', customer, '客户')
    try:
        amount = Decimal(str(data.get('amount')))
    except Exception:
        raise HTTPException(400, "收款金额无效")
    if amount <= 0:
        raise HTTPException(400, "收款金额必须大于 0")
    payment_date = parse_dt(data.get('payment_date')) or datetime.now()
    payment = Payment(
        payment_no=next_no(db, 'payment'),
        contract_id=data.get('contract_id') or None,
        customer_id=customer_id,
        service_id=data.get('service_id') or None,
        payment_date=payment_date,
        payment_type=data.get('payment_type') or 'other',
        amount=amount,
        currency=data.get('currency') or 'CNY',
        payment_method=data.get('payment_method'),
        transaction_no=data.get('transaction_no'),
        bank_account=data.get('bank_account'),
        payer_name=data.get('payer_name') or customer.name,
        payer_account=data.get('payer_account'),
        invoice_no=data.get('invoice_no'),
        invoice_date=parse_dt(data.get('invoice_date')),
        legal_entity_id=data.get('legal_entity_id') or None,
        payment_kind='receipt',
        remark=data.get('remark'),
        created_by=me.id,
    )
    db.add(payment)
    db.flush()

    allocs = data.get('allocations') or []
    if not allocs:
        if payment.service_id:
            allocs = [{"biz_type": "service", "biz_id": payment.service_id, "amount": float(amount)}]
        elif payment.contract_id:
            allocs = [{"biz_type": "contract", "biz_id": payment.contract_id, "amount": float(amount)}]
    total_alloc = sum(Decimal(str(a.get('amount') or 0)) for a in allocs)
    if total_alloc > amount:
        raise HTTPException(400, f"核销合计 {total_alloc} 超过收款金额 {amount}")
    for a in allocs:
        amt = Decimal(str(a.get('amount') or 0))
        if amt <= 0:
            continue
        biz_type = a.get('biz_type') or 'contract'
        biz_id = a.get('biz_id')
        if not biz_id:
            raise HTTPException(400, "核销对象不能为空")
        _check_biz_scope(db, me, biz_type, biz_id)
        alloc = PaymentAllocation(payment_id=payment.id, biz_type=biz_type, biz_id=int(biz_id),
                                  plan_id=a.get('plan_id') or None, amount=amt,
                                  remark=a.get('remark'), created_by=me.id)
        db.add(alloc)
        db.flush()
        if alloc.plan_id:
            recalc_plan(db, alloc.plan_id)
        if biz_type == 'service':
            recalc_service_paid(db, int(biz_id))
    # 首次成交时间
    if not customer.first_deal_at:
        customer.first_deal_at = datetime.now()
        if customer.status in ('lead', 'intentional', 'negotiating', 'potential', 'following'):
            customer.status = 'deal'
    apply_commission_for_payment(db, payment)
    svc = db.query(Service).filter(Service.id == payment.service_id).first() if payment.service_id else None
    log_change(
        db, me.id, '收款管理', 'CREATE',
        f"登记收款 {payment.payment_no} 金额 {amount}，客户：{customer.name}，"
        f"服务：{(svc.name if svc else '-')}，支付方式：{payment.payment_method or '-'}",
        before=None,
        after={'amount': amount, 'customer': customer.name,
               'service': svc.name if svc else None, 'payment_method': payment.payment_method},
        labels={'amount': '金额', 'customer': '客户', 'service': '服务', 'payment_method': '支付方式'},
    )
    db.commit()
    db.refresh(payment)
    return ok(_payment_dict(db, payment), "收款登记成功")


@router.post("/refund", response_model=dict)
async def refund_payment(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    """退款/冲销：生成负数收款单并必挂原收款单，自动按原核销比例冲减"""
    oid = data.get('original_payment_id')
    orig = db.query(Payment).filter(Payment.id == oid, Payment.is_deleted == 0).first()
    if not orig:
        raise HTTPException(404, "原收款单不存在")
    ensure_in_scope(db, me, 'payment', orig, '原收款单')
    if orig.payment_kind == 'refund':
        raise HTTPException(400, "退款单不能再次退款")
    try:
        amount = abs(Decimal(str(data.get('amount'))))
    except Exception:
        raise HTTPException(400, "退款金额无效")
    if amount <= 0:
        raise HTTPException(400, "退款金额必须大于 0")
    refunded = Decimal('0')
    for r in db.query(Payment).filter(Payment.original_payment_id == orig.id,
                                      Payment.payment_kind == 'refund', Payment.is_deleted == 0).all():
        refunded += abs(Decimal(str(r.amount or 0)))
    if refunded + amount > Decimal(str(orig.amount or 0)):
        raise HTTPException(400, f"累计退款 {refunded + amount} 超过原收款 {orig.amount}")

    refund = Payment(
        payment_no=next_no(db, 'payment'),
        customer_id=orig.customer_id, contract_id=orig.contract_id, service_id=orig.service_id,
        payment_date=parse_dt(data.get('payment_date')) or datetime.now(),
        payment_type=orig.payment_type, amount=-amount, currency=orig.currency,
        payment_method=data.get('payment_method') or orig.payment_method,
        legal_entity_id=orig.legal_entity_id, payment_kind='refund',
        original_payment_id=orig.id,
        remark=data.get('remark') or data.get('reason') or f"退款冲销原单 {orig.payment_no}",
        created_by=me.id,
    )
    db.add(refund)
    db.flush()

    # 按原核销明细反向冲减
    remaining = amount
    orig_allocs = db.query(PaymentAllocation).filter(
        PaymentAllocation.payment_id == orig.id, PaymentAllocation.is_deleted == 0
    ).order_by(PaymentAllocation.id).all()
    for oa in orig_allocs:
        if remaining <= 0:
            break
        take = min(Decimal(str(oa.amount or 0)), remaining)
        if take <= 0:
            continue
        db.add(PaymentAllocation(payment_id=refund.id, biz_type=oa.biz_type, biz_id=oa.biz_id,
                                 plan_id=oa.plan_id, amount=-take, remark=f"退款冲销 {orig.payment_no}",
                                 created_by=me.id))
        db.flush()
        if oa.plan_id:
            recalc_plan(db, oa.plan_id)
        if oa.biz_type == 'service':
            recalc_service_paid(db, oa.biz_id)
        remaining -= take
    if remaining > 0 and not orig_allocs:
        if orig.service_id:
            db.add(PaymentAllocation(payment_id=refund.id, biz_type='service', biz_id=orig.service_id,
                                     amount=-remaining, remark=f"退款冲销 {orig.payment_no}", created_by=me.id))
            recalc_service_paid(db, orig.service_id)
        elif orig.contract_id:
            db.add(PaymentAllocation(payment_id=refund.id, biz_type='contract', biz_id=orig.contract_id,
                                     amount=-remaining, remark=f"退款冲销 {orig.payment_no}", created_by=me.id))
    apply_commission_for_payment(db, refund)
    cust = db.query(Customer).filter(Customer.id == refund.customer_id).first()
    svc = db.query(Service).filter(Service.id == refund.service_id).first() if refund.service_id else None
    log_change(
        db, me.id, '收款管理', 'CREATE',
        f"退款冲销 {refund.payment_no}（原单 {orig.payment_no}）金额 -{amount}，"
        f"客户：{(cust.name if cust else '-')}，服务：{(svc.name if svc else '-')}，"
        f"支付方式：{refund.payment_method or '-'}",
        before=None,
        after={'amount': -amount, 'customer': cust.name if cust else None,
               'service': svc.name if svc else None, 'payment_method': refund.payment_method},
        labels={'amount': '退款金额', 'customer': '客户', 'service': '服务', 'payment_method': '支付方式'},
    )
    db.commit()
    db.refresh(refund)
    return ok(_payment_dict(db, refund), "退款单已生成")


@router.get("/{payment_id}/allocations", response_model=dict)
async def list_allocations(payment_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    p = db.query(Payment).filter(Payment.id == payment_id, Payment.is_deleted == 0).first()
    if not p:
        raise HTTPException(404, "收款单不存在")
    ensure_in_scope(db, db.query(User).filter(User.id == uid).first(), 'payment', p, '收款单')
    rows = db.query(PaymentAllocation).filter(PaymentAllocation.payment_id == payment_id,
                                              PaymentAllocation.is_deleted == 0).order_by(PaymentAllocation.id).all()
    total = sum(Decimal(str(a.amount or 0)) for a in rows)
    return ok({
        "payment": _payment_dict(db, p),
        "items": [_alloc_dict(db, a) for a in rows],
        "allocated_total": float(total),
        "unallocated": float(Decimal(str(p.amount or 0)) - total),
    })


@router.post("/{payment_id}/allocations", response_model=dict)
async def add_allocation(payment_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    p = db.query(Payment).filter(Payment.id == payment_id, Payment.is_deleted == 0).first()
    if not p:
        raise HTTPException(404, "收款单不存在")
    ensure_in_scope(db, me, 'payment', p, '收款单')
    try:
        amt = Decimal(str(data.get('amount')))
    except Exception:
        raise HTTPException(400, "核销金额无效")
    if p.payment_kind == 'refund' and amt > 0:
        raise HTTPException(400, "退款单只能录入负数核销")
    if p.payment_kind == 'receipt' and amt <= 0:
        raise HTTPException(400, "收款单核销金额必须大于 0")
    biz_type = data.get('biz_type')
    if biz_type not in ('contract', 'service', 'case', 'plan'):
        raise HTTPException(400, "核销对象类型无效")
    biz_id = data.get('biz_id')
    if not biz_id:
        raise HTTPException(400, "核销对象不能为空")
    _check_biz_scope(db, me, biz_type, biz_id)
    existing = sum(Decimal(str(a.amount or 0)) for a in db.query(PaymentAllocation).filter(
        PaymentAllocation.payment_id == payment_id, PaymentAllocation.is_deleted == 0).all())
    if p.payment_kind == 'receipt' and existing + amt > Decimal(str(p.amount or 0)):
        raise HTTPException(400, f"核销合计超过收款金额，剩余可核销 {Decimal(str(p.amount)) - existing}")
    alloc = PaymentAllocation(payment_id=payment_id, biz_type=biz_type, biz_id=int(biz_id),
                              plan_id=data.get('plan_id') or None, amount=amt,
                              remark=data.get('remark'), created_by=me.id)
    db.add(alloc)
    db.flush()
    if alloc.plan_id:
        recalc_plan(db, alloc.plan_id)
    if biz_type == 'service':
        recalc_service_paid(db, int(biz_id))
    db.commit()
    db.refresh(alloc)
    return ok(_alloc_dict(db, alloc), "核销成功")


@router.delete("/allocations/{alloc_id}", response_model=dict)
async def delete_allocation(alloc_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    a = db.query(PaymentAllocation).filter(PaymentAllocation.id == alloc_id, PaymentAllocation.is_deleted == 0).first()
    if not a:
        raise HTTPException(404, "核销记录不存在")
    ensure_in_scope(db, me, 'payment_allocation', a, '核销记录')
    a.is_deleted = 1
    db.flush()
    if a.plan_id:
        recalc_plan(db, a.plan_id)
    if a.biz_type == 'service':
        recalc_service_paid(db, a.biz_id)
    db.commit()
    return ok(None, "已取消核销")


# ============================ 回款计划 ============================
def _plan_dict(db, p):
    ct = db.query(Contract).filter(Contract.id == p.contract_id).first() if p.contract_id else None
    sv = db.query(Service).filter(Service.id == p.service_id).first() if p.service_id else None
    cust = db.query(Customer).filter(Customer.id == ct.customer_id).first() if ct else (
        db.query(Customer).filter(Customer.id == sv.customer_id).first() if sv else None)
    status = p.status
    if status == 'pending' and p.planned_date and p.planned_date.date() < date.today():
        status = 'overdue'
    return {
        "id": p.id, "contract_id": p.contract_id, "contract_name": ct.name if ct else None,
        "service_id": p.service_id, "service_name": sv.name if sv else None,
        "customer_name": cust.name if cust else None, "period_no": p.period_no,
        "stage_name": p.stage_name, "stage_order": p.stage_order, "payment_type": p.payment_type,
        "planned_amount": num(p.planned_amount), "planned_date": d(p.planned_date),
        "paid_amount": num(p.paid_amount), "actual_amount": num(p.actual_amount),
        "actual_date": d(p.actual_date), "status": status, "trigger_condition": p.trigger_condition,
        "remark": p.remark,
    }


@router.get("/plans/list", response_model=dict)
async def list_plans(status: Optional[str] = Query(None), customer_name: Optional[str] = Query(None),
                     db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(PaymentPlan).filter(PaymentPlan.is_deleted == 0).order_by(
        PaymentPlan.planned_date.asc(), PaymentPlan.id.asc()).all()
    me = db.query(User).filter(User.id == uid).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            rows = [p for p in rows if entity_in_scope(db, me, 'payment_plan', p)]
    items = [_plan_dict(db, p) for p in rows]
    if status:
        items = [x for x in items if x['status'] == status]
    if customer_name:
        items = [x for x in items if customer_name in (x['customer_name'] or '')]
    total_planned = sum(float(x['planned_amount'] or 0) for x in items)
    total_paid = sum(float(x['paid_amount'] or 0) for x in items)
    return ok({
        "items": items, "total_planned": round(total_planned, 2), "total_paid": round(total_paid, 2),
        "overdue_count": sum(1 for x in items if x['status'] == 'overdue'),
    })


@router.post("/plans", response_model=dict)
async def create_plan(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if not data.get('stage_name'):
        raise HTTPException(400, "阶段名称不能为空")
    if data.get('contract_id') is None and data.get('service_id') is None:
        raise HTTPException(400, "回款计划必须关联合同或服务单")
    if data.get('contract_id'):
        _check_biz_scope(db, me, 'contract', data.get('contract_id'))
    if data.get('service_id'):
        _check_biz_scope(db, me, 'service', data.get('service_id'))
    plan = PaymentPlan(
        contract_id=data.get('contract_id') or None, service_id=data.get('service_id') or None,
        period_no=data.get('period_no'), stage_name=data['stage_name'],
        stage_order=data.get('stage_order', 0), payment_type=data.get('payment_type') or 'progress',
        trigger_condition=data.get('trigger_condition'),
        planned_amount=Decimal(str(data.get('planned_amount') or 0)),
        planned_date=parse_dt(data.get('planned_date')), share_ratio=data.get('share_ratio'),
        share_base_amount=data.get('share_base_amount'), remark=data.get('remark'),
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return ok(_plan_dict(db, plan), "回款计划已创建")


@router.put("/plans/{plan_id}", response_model=dict)
async def update_plan(plan_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    plan = db.query(PaymentPlan).filter(PaymentPlan.id == plan_id, PaymentPlan.is_deleted == 0).first()
    if not plan:
        raise HTTPException(404, "回款计划不存在")
    ensure_in_scope(db, me, 'payment_plan', plan, '回款计划')
    for k in ('stage_name', 'payment_type', 'trigger_condition', 'remark', 'period_no', 'stage_order'):
        if k in data:
            setattr(plan, k, data[k])
    if 'planned_amount' in data:
        plan.planned_amount = Decimal(str(data['planned_amount'] or 0))
    if 'planned_date' in data:
        plan.planned_date = parse_dt(data['planned_date'])
    if 'status' in data and data['status'] != 'overdue':
        plan.status = data['status']
    db.commit()
    return ok(_plan_dict(db, plan), "更新成功")


@router.delete("/plans/{plan_id}", response_model=dict)
async def delete_plan(plan_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    plan = db.query(PaymentPlan).filter(PaymentPlan.id == plan_id, PaymentPlan.is_deleted == 0).first()
    if not plan:
        raise HTTPException(404, "回款计划不存在")
    ensure_in_scope(db, me, 'payment_plan', plan, '回款计划')
    plan.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")
