"""
财务扩展路由：对外付款单（合作方/供应商）、费用（代垫诉讼费/报销/成本）、服务单毛利与汇总
"""
from datetime import datetime, date
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, num, d, parse_dt, parse_date, get_me, get_uid, next_no, log_op, scope_user_ids, ensure_in_scope
from app.services.approval_flow import create_approval
from app.models.finance_ext import Payout, Expense, PaymentAllocation
from app.models.basedata import LegalEntity, Partner
from app.models.opportunity import Contract
from app.models.service import Service
from app.models.case import Case
from app.models.customer import Customer
from app.models.payment import Payment
from app.models.user import User

router = APIRouter()  # -> /finance


def _name_of(db, model, id_, attr='name'):
    if not id_:
        return None
    obj = db.query(model).filter(model.id == id_).first()
    return getattr(obj, attr, None) if obj else None


def _payout_dict(db, p: Payout):
    return {
        "id": p.id, "payout_no": p.payout_no, "legal_entity_id": p.legal_entity_id,
        "legal_entity_name": _name_of(db, LegalEntity, p.legal_entity_id),
        "partner_id": p.partner_id, "partner_name": _name_of(db, Partner, p.partner_id),
        "contract_id": p.contract_id, "contract_name": _name_of(db, Contract, p.contract_id),
        "service_id": p.service_id, "service_name": _name_of(db, Service, p.service_id),
        "case_id": p.case_id, "amount": num(p.amount), "payout_date": d(p.payout_date),
        "payment_method": p.payment_method, "bank_account": p.bank_account,
        "receiver_account": p.receiver_account, "voucher_no": p.voucher_no, "reason": p.reason,
        "status": p.status, "remark": p.remark,
        "created_by_name": _name_of(db, User, p.created_by, 'real_name'),
        "created_at": d(p.created_at),
    }


def _expense_dict(db, e: Expense):
    return {
        "id": e.id, "expense_no": e.expense_no, "expense_type": e.expense_type,
        "title": e.title, "amount": num(e.amount), "expense_date": d(e.expense_date),
        "legal_entity_id": e.legal_entity_id,
        "legal_entity_name": _name_of(db, LegalEntity, e.legal_entity_id),
        "customer_id": e.customer_id, "customer_name": _name_of(db, Customer, e.customer_id),
        "service_id": e.service_id, "service_name": _name_of(db, Service, e.service_id),
        "case_id": e.case_id, "payable_to_partner_id": e.payable_to_partner_id,
        "partner_name": _name_of(db, Partner, e.payable_to_partner_id),
        "is_billable": e.is_billable, "status": e.status, "remark": e.remark,
        "created_by_name": _name_of(db, User, e.created_by, 'real_name'),
        "created_at": d(e.created_at),
    }


# ============================ 对外付款单 ============================
@router.get("/payouts", response_model=dict)
async def list_payouts(keyword: Optional[str] = Query(None), status: Optional[str] = Query(None),
                       partner_id: Optional[int] = Query(None), service_id: Optional[int] = Query(None),
                       page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=1000),
                       db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(Payout).filter(Payout.is_deleted == 0)
    me = db.query(User).filter(User.id == uid).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            q = q.filter(Payout.created_by.in_(ids))
    if keyword:
        q = q.filter(Payout.reason.contains(keyword) | Payout.payout_no.contains(keyword)
                     | Payout.voucher_no.contains(keyword))
    if status:
        q = q.filter(Payout.status == status)
    if partner_id:
        q = q.filter(Payout.partner_id == partner_id)
    if service_id:
        q = q.filter(Payout.service_id == service_id)
    total = q.count()
    rows = q.order_by(Payout.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ok({"items": [_payout_dict(db, r) for r in rows], "total": total, "page": page,
               "page_size": page_size, "total_pages": (total + page_size - 1) // page_size})


@router.post("/payouts", response_model=dict)
async def create_payout(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    try:
        amount = Decimal(str(data.get('amount')))
    except Exception:
        raise HTTPException(400, "付款金额无效")
    if amount <= 0:
        raise HTTPException(400, "付款金额必须大于 0")
    if not data.get('reason') and not data.get('partner_id'):
        raise HTTPException(400, "请填写收款方或付款事由")
    p = Payout(
        payout_no=next_no(db, 'payout'),
        legal_entity_id=data.get('legal_entity_id') or None,
        partner_id=data.get('partner_id') or None,
        contract_id=data.get('contract_id') or None,
        service_id=data.get('service_id') or None,
        case_id=data.get('case_id') or None,
        amount=amount, payout_date=parse_date(data.get('payout_date')) or date.today(),
        payment_method=data.get('payment_method'), bank_account=data.get('bank_account'),
        receiver_account=data.get('receiver_account'), voucher_no=data.get('voucher_no'),
        reason=data.get('reason'), status='pending', remark=data.get('remark'),
        created_by=me.id,
    )
    db.add(p)
    db.flush()
    ap = create_approval(
        db, 'payout', 'payout', p.id, f"对外付款 {p.payout_no} ¥{amount}",
        amount=amount, content_json={"payout_no": p.payout_no, "partner_id": p.partner_id,
                                     "reason": p.reason, "service_id": p.service_id},
        applicant=me,
    )
    p.status = 'approved' if ap.status == 'approved' else 'pending'
    log_op(db, me, '财务管理', f"新建付款单 {p.payout_no} ¥{amount}", 'CREATE')
    db.commit()
    db.refresh(p)
    return ok({**_payout_dict(db, p), "approval_id": ap.id, "approval_status": ap.status}, "付款单已创建")


@router.put("/payouts/{payout_id}", response_model=dict)
async def update_payout(payout_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    p = db.query(Payout).filter(Payout.id == payout_id, Payout.is_deleted == 0).first()
    if not p:
        raise HTTPException(404, "付款单不存在")
    ensure_in_scope(db, me, 'payout', p, '付款单')
    if p.status in ('paid', 'cancelled'):
        raise HTTPException(400, "已付款/已作废单据不可修改")
    for k in ('legal_entity_id', 'partner_id', 'contract_id', 'service_id', 'case_id', 'payment_method',
              'bank_account', 'receiver_account', 'voucher_no', 'reason', 'remark'):
        if k in data:
            setattr(p, k, data[k] or None if k.endswith('_id') else data[k])
    if 'amount' in data:
        p.amount = Decimal(str(data['amount'] or 0))
    if 'payout_date' in data:
        p.payout_date = parse_date(data['payout_date'])
    db.commit()
    return ok(_payout_dict(db, p), "更新成功")


@router.delete("/payouts/{payout_id}", response_model=dict)
async def delete_payout(payout_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    p = db.query(Payout).filter(Payout.id == payout_id, Payout.is_deleted == 0).first()
    if not p:
        raise HTTPException(404, "付款单不存在")
    ensure_in_scope(db, me, 'payout', p, '付款单')
    if p.status == 'paid':
        raise HTTPException(400, "已付款单据不可删除")
    p.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


@router.post("/payouts/{payout_id}/mark-paid", response_model=dict)
async def mark_payout_paid(payout_id: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                           me: User = Depends(get_me)):
    p = db.query(Payout).filter(Payout.id == payout_id, Payout.is_deleted == 0).first()
    if not p:
        raise HTTPException(404, "付款单不存在")
    ensure_in_scope(db, me, 'payout', p, '付款单')
    if p.status == 'cancelled':
        raise HTTPException(400, "付款单已作废")
    if p.status == 'pending':
        raise HTTPException(400, "付款单待审批通过后才能标记已付款")
    p.status = 'paid'
    if data.get('voucher_no'):
        p.voucher_no = data['voucher_no']
    if data.get('payout_date'):
        p.payout_date = parse_date(data['payout_date'])
    db.commit()
    return ok(_payout_dict(db, p), "已标记付款")


# ============================ 费用 ============================
@router.get("/expenses", response_model=dict)
async def list_expenses(keyword: Optional[str] = Query(None), expense_type: Optional[str] = Query(None),
                        status: Optional[str] = Query(None), service_id: Optional[int] = Query(None),
                        customer_id: Optional[int] = Query(None),
                        page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=1000),
                        db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(Expense).filter(Expense.is_deleted == 0)
    me = db.query(User).filter(User.id == uid).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            q = q.filter(Expense.created_by.in_(ids))
    if keyword:
        q = q.filter(Expense.title.contains(keyword) | Expense.expense_no.contains(keyword))
    if expense_type:
        q = q.filter(Expense.expense_type == expense_type)
    if status:
        q = q.filter(Expense.status == status)
    if service_id:
        q = q.filter(Expense.service_id == service_id)
    if customer_id:
        q = q.filter(Expense.customer_id == customer_id)
    total = q.count()
    rows = q.order_by(Expense.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ok({"items": [_expense_dict(db, r) for r in rows], "total": total, "page": page,
               "page_size": page_size, "total_pages": (total + page_size - 1) // page_size})


@router.post("/expenses", response_model=dict)
async def create_expense(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if not data.get('title'):
        raise HTTPException(400, "费用名称不能为空")
    try:
        amount = Decimal(str(data.get('amount')))
    except Exception:
        raise HTTPException(400, "费用金额无效")
    if amount <= 0:
        raise HTTPException(400, "费用金额必须大于 0")
    e = Expense(
        expense_no=next_no(db, 'expense'), expense_type=data.get('expense_type') or 'advance',
        title=data['title'], amount=amount,
        expense_date=parse_date(data.get('expense_date')) or date.today(),
        legal_entity_id=data.get('legal_entity_id') or None,
        customer_id=data.get('customer_id') or None,
        service_id=data.get('service_id') or None,
        case_id=data.get('case_id') or None,
        payable_to_partner_id=data.get('payable_to_partner_id') or None,
        is_billable=data.get('is_billable', 0), status='pending',
        remark=data.get('remark'), created_by=me.id,
    )
    db.add(e)
    db.flush()
    ap = create_approval(
        db, 'expense', 'expense', e.id, f"费用：{e.title} ¥{amount}",
        amount=amount, content_json={"expense_no": e.expense_no, "title": e.title,
                                     "expense_type": e.expense_type, "service_id": e.service_id},
        applicant=me,
    )
    e.status = 'approved' if ap.status == 'approved' else 'pending'
    log_op(db, me, '财务管理', f"新建费用 {e.expense_no} {e.title} ¥{amount}", 'CREATE')
    db.commit()
    db.refresh(e)
    return ok({**_expense_dict(db, e), "approval_id": ap.id, "approval_status": ap.status}, "费用已创建")


@router.put("/expenses/{expense_id}", response_model=dict)
async def update_expense(expense_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    e = db.query(Expense).filter(Expense.id == expense_id, Expense.is_deleted == 0).first()
    if not e:
        raise HTTPException(404, "费用不存在")
    ensure_in_scope(db, me, 'expense', e, '费用单')
    if e.status in ('settled', 'cancelled'):
        raise HTTPException(400, "已结算/已作废费用不可修改")
    for k in ('expense_type', 'title', 'legal_entity_id', 'customer_id', 'service_id', 'case_id',
              'payable_to_partner_id', 'is_billable', 'remark'):
        if k in data:
            setattr(e, k, data[k])
    if 'amount' in data:
        e.amount = Decimal(str(data['amount'] or 0))
    if 'expense_date' in data:
        e.expense_date = parse_date(data['expense_date'])
    db.commit()
    return ok(_expense_dict(db, e), "更新成功")


@router.delete("/expenses/{expense_id}", response_model=dict)
async def delete_expense(expense_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    e = db.query(Expense).filter(Expense.id == expense_id, Expense.is_deleted == 0).first()
    if not e:
        raise HTTPException(404, "费用不存在")
    ensure_in_scope(db, me, 'expense', e, '费用单')
    if e.status == 'settled':
        raise HTTPException(400, "已结算费用不可删除")
    e.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


@router.post("/expenses/{expense_id}/settle", response_model=dict)
async def settle_expense(expense_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    e = db.query(Expense).filter(Expense.id == expense_id, Expense.is_deleted == 0).first()
    if not e:
        raise HTTPException(404, "费用不存在")
    ensure_in_scope(db, me, 'expense', e, '费用单')
    if e.status == 'cancelled':
        raise HTTPException(400, "已作废费用不可结算")
    if e.status == 'pending':
        raise HTTPException(400, "费用待审批通过后才能结算")
    e.status = 'settled'
    db.commit()
    return ok(_expense_dict(db, e), "已结算")


# ============================ 财务汇总 ============================
@router.get("/summary", response_model=dict)
async def finance_summary(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    receipts = db.query(Payment).filter(Payment.is_deleted == 0).all()
    total_received = sum(Decimal(str(p.amount or 0)) for p in receipts)
    payouts = db.query(Payout).filter(Payout.is_deleted == 0, Payout.status.in_(['approved', 'paid'])).all()
    expenses = db.query(Expense).filter(Expense.is_deleted == 0, Expense.status.in_(['approved', 'settled'])).all()
    total_payout = sum(Decimal(str(x.amount or 0)) for x in payouts)
    total_expense = sum(Decimal(str(x.amount or 0)) for x in expenses)
    # 按服务单汇总毛利
    svc_rows = []
    for s in db.query(Service).filter(Service.is_deleted == 0).all():
        alloc = db.query(func.coalesce(func.sum(PaymentAllocation.amount), 0)).filter(
            PaymentAllocation.biz_type == 'service', PaymentAllocation.biz_id == s.id,
            PaymentAllocation.is_deleted == 0).scalar()
        alloc_pids = {a[0] for a in db.query(PaymentAllocation.payment_id).filter(
            PaymentAllocation.biz_type == 'service', PaymentAllocation.biz_id == s.id,
            PaymentAllocation.is_deleted == 0).all()}
        direct = sum(Decimal(str(p.amount or 0)) for p in db.query(Payment).filter(
            Payment.service_id == s.id, Payment.is_deleted == 0).all() if p.id not in alloc_pids)
        rec = Decimal(str(alloc or 0)) + direct
        po = sum((Decimal(str(x.amount or 0)) for x in payouts if x.service_id == s.id), Decimal('0'))
        ex = sum((Decimal(str(x.amount or 0)) for x in expenses if x.service_id == s.id), Decimal('0'))
        svc_rows.append({"service_id": s.id, "service_no": s.service_no, "name": s.name,
                         "customer_name": _name_of(db, Customer, s.customer_id),
                         "received": float(rec), "payouts": float(po), "expenses": float(ex),
                         "gross_profit": float(rec - po - ex)})
    svc_rows.sort(key=lambda x: -x['gross_profit'])
    return ok({
        "total_received": float(total_received), "total_payout": float(total_payout),
        "total_expense": float(total_expense),
        "gross_profit": float(total_received - total_payout - total_expense),
        "services": svc_rows[:100],
    })
