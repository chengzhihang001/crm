"""
收款管理路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from typing import Optional, List
from datetime import datetime, date

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.payment import Payment, PaymentPlan, PaymentReminder
from app.models.customer import Customer
from app.models.opportunity import Contract
from app.models.user import User
from app.api.common import scope_user_ids, check_scope_by_uid, d, log_change
from app.utils.excel import xlsx_response
from app.schemas import (
    PaymentCreate, PaymentUpdate, PaymentResponse, PaymentListResponse,
    ReconcileRequest, PaymentFilterParams,
    PaymentPlanCreate, PaymentPlanUpdate, PaymentPlanResponse, PaymentPlanListResponse,
    PaymentReminderResponse, PaymentReminderListResponse, PaymentReminderFilterParams
)

router = APIRouter()


from app.api.common import get_active_uid as get_current_user_id


@router.get("", response_model=dict)
async def get_payments(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    customer_id: Optional[int] = Query(None, description="客户ID"),
    contract_id: Optional[int] = Query(None, description="合同ID"),
    payment_type: Optional[str] = Query(None, description="收款类型"),
    reconciliation_status: Optional[str] = Query(None, description="核对状态"),
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取收款列表"""
    query = db.query(Payment).filter(Payment.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
            query = query.filter(or_(Payment.customer_id.in_(cust_ids), Payment.created_by.in_(ids)))
    
    # 应用筛选条件
    if keyword:
        kw_cust_ids = db.query(Customer.id).filter(Customer.name.contains(keyword))
        query = query.filter(
            or_(
                Payment.payment_no.contains(keyword),
                Payment.transaction_no.contains(keyword),
                Payment.remark.contains(keyword),
                Payment.invoice_no.contains(keyword),
                Payment.customer_id.in_(kw_cust_ids)
            )
        )
    if customer_id:
        query = query.filter(Payment.customer_id == customer_id)
    if contract_id:
        query = query.filter(Payment.contract_id == contract_id)
    if payment_type:
        query = query.filter(Payment.payment_type == payment_type)
    if reconciliation_status:
        query = query.filter(Payment.reconciliation_status == reconciliation_status)
    if start_date:
        query = query.filter(Payment.payment_date >= start_date)
    if end_date:
        query = query.filter(Payment.payment_date <= end_date)
    
    # 统计总数
    total = query.count()
    
    # 统计金额（与列表同口径，按筛选条件与数据范围）
    rows_amt = query.with_entities(Payment.amount, Payment.reconciliation_status).all()
    total_amount = sum((r[0] or 0) for r in rows_amt)
    confirmed_amount = sum((r[0] or 0) for r in rows_amt if r[1] == "confirmed")
    pending_amount = sum((r[0] or 0) for r in rows_amt if r[1] == "pending")
    
    # 分页
    payments = query.order_by(Payment.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    # 构建响应数据
    items = []
    for payment in payments:
        customer = db.query(Customer).filter(Customer.id == payment.customer_id).first()
        customer_info = {"id": customer.id, "name": customer.name} if customer else None
        
        contract = db.query(Contract).filter(Contract.id == payment.contract_id).first()
        contract_info = {"id": contract.id, "contract_no": contract.contract_no, "name": contract.name} if contract else None
        
        reconciled_by = None
        if payment.reconciled_by:
            user = db.query(User).filter(User.id == payment.reconciled_by).first()
            if user:
                reconciled_by = {"id": user.id, "real_name": user.real_name}
        
        items.append({
            "id": payment.id,
            "payment_no": payment.payment_no,
            "payment_date": payment.payment_date,
            "payment_type": payment.payment_type,
            "amount": float(payment.amount),
            "currency": payment.currency,
            "payment_method": payment.payment_method,
            "transaction_no": payment.transaction_no,
            "invoice_no": payment.invoice_no,
            "invoice_date": payment.invoice_date,
            "reconciliation_status": payment.reconciliation_status,
            "reconciled_at": payment.reconciled_at,
            "reconciled_by": reconciled_by,
            "remark": payment.remark,
            "payment_kind": payment.payment_kind,
            "original_payment_id": payment.original_payment_id,
            "service_id": payment.service_id,
            "legal_entity_id": payment.legal_entity_id,
            "customer": customer_info,
            "contract": contract_info,
            "created_at": payment.created_at
        })
    
    total_pages = (total + page_size - 1) // page_size
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "statistics": {
                "total_amount": float(total_amount),
                "confirmed_amount": float(confirmed_amount),
                "pending_amount": float(pending_amount)
            }
        }
    }


@router.post("", response_model=dict)
async def create_payment(
    data: PaymentCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建收款记录"""
    # 检查客户是否存在
    customer = db.query(Customer).filter(
        Customer.id == data.customer_id,
        Customer.is_deleted == 0
    ).first()
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="客户不存在"
        )
    
    # 检查合同是否存在
    contract = db.query(Contract).filter(
        Contract.id == data.contract_id,
        Contract.is_deleted == 0
    ).first()
    
    if not contract:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="合同不存在"
        )
    
    # 生成收款单号
    count = db.query(func.count(Payment.id)).scalar()
    payment_no = f"P{datetime.now().strftime('%Y%m%d')}{count + 1:04d}"
    
    # 创建收款记录
    payment = Payment(
        payment_no=payment_no,
        contract_id=data.contract_id,
        customer_id=data.customer_id,
        service_id=data.service_id,
        payment_date=data.payment_date,
        payment_type=data.payment_type,
        amount=data.amount,
        currency=data.currency,
        payment_method=data.payment_method,
        transaction_no=data.transaction_no,
        bank_account=data.bank_account,
        payer_name=data.payer_name,
        payer_account=data.payer_account,
        invoice_no=data.invoice_no,
        invoice_date=data.invoice_date,
        remark=data.remark,
        created_by=current_user_id
    )
    
    db.add(payment)
    db.flush()
    log_change(
        db, current_user_id, '收款管理', 'CREATE',
        f"登记收款 {payment.payment_no} 金额 {data.amount}，客户：{customer.name}，"
        f"支付方式：{data.payment_method or '-'}",
        before=None,
        after={'amount': data.amount, 'customer': customer.name, 'payment_method': data.payment_method},
        labels={'amount': '金额', 'customer': '客户', 'payment_method': '支付方式'},
    )
    db.commit()
    db.refresh(payment)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": payment.id,
            "payment_no": payment.payment_no,
            "created_at": payment.created_at
        }
    }


@router.get("/export")
def export_payments(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    customer_id: Optional[int] = Query(None, description="客户ID"),
    contract_id: Optional[int] = Query(None, description="合同ID"),
    payment_type: Optional[str] = Query(None, description="收款类型"),
    reconciliation_status: Optional[str] = Query(None, description="核对状态"),
    start_date: Optional[date] = Query(None, description="开始日期"),
    end_date: Optional[date] = Query(None, description="结束日期"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """导出收款列表（xlsx，沿用列表筛选与数据范围）"""
    query = db.query(Payment).filter(Payment.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
            query = query.filter(or_(Payment.customer_id.in_(cust_ids), Payment.created_by.in_(ids)))
    if keyword:
        kw_cust_ids = db.query(Customer.id).filter(Customer.name.contains(keyword))
        query = query.filter(or_(
            Payment.payment_no.contains(keyword),
            Payment.transaction_no.contains(keyword),
            Payment.remark.contains(keyword),
            Payment.invoice_no.contains(keyword),
            Payment.customer_id.in_(kw_cust_ids),
        ))
    if customer_id:
        query = query.filter(Payment.customer_id == customer_id)
    if contract_id:
        query = query.filter(Payment.contract_id == contract_id)
    if payment_type:
        query = query.filter(Payment.payment_type == payment_type)
    if reconciliation_status:
        query = query.filter(Payment.reconciliation_status == reconciliation_status)
    if start_date:
        query = query.filter(Payment.payment_date >= start_date)
    if end_date:
        query = query.filter(Payment.payment_date <= end_date)
    rows_data = query.order_by(Payment.created_at.desc()).all()
    headers = ["收款单号", "收款日期", "客户名称", "合同名称", "收/退款", "款项类型", "收款方式",
               "金额", "核对状态", "交易流水号", "付款方", "发票号", "备注", "登记人", "创建时间"]
    kind_map = {'receipt': '收款', 'refund': '退款'}
    rec_map = {'pending': '待核对', 'confirmed': '已核对'}
    rows = []
    for p_ in rows_data:
        cust = db.query(Customer).filter(Customer.id == p_.customer_id).first()
        ct = db.query(Contract).filter(Contract.id == p_.contract_id).first() if p_.contract_id else None
        creator = db.query(User).filter(User.id == p_.created_by).first() if p_.created_by else None
        rows.append([
            p_.payment_no, d(p_.payment_date), cust.name if cust else '', ct.name if ct else '',
            kind_map.get(p_.payment_kind, p_.payment_kind or ''), p_.payment_type or '',
            p_.payment_method or '', float(p_.amount) if p_.amount is not None else '',
            rec_map.get(p_.reconciliation_status, p_.reconciliation_status or ''),
            p_.transaction_no or '', getattr(p_, 'payer_name', None) or '', p_.invoice_no or '',
            p_.remark or '', (creator.real_name or creator.username) if creator else '', d(p_.created_at),
        ])
    return xlsx_response("收款列表", headers, rows, sheet_title="收款列表")


@router.get("/{payment_id}", response_model=dict)
async def get_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取收款详情"""
    payment = db.query(Payment).filter(
        Payment.id == payment_id,
        Payment.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'payment', payment, '收款单')
    
    if not payment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="收款记录不存在"
        )
    
    customer = db.query(Customer).filter(Customer.id == payment.customer_id).first()
    customer_info = {"id": customer.id, "name": customer.name} if customer else None
    
    contract = db.query(Contract).filter(Contract.id == payment.contract_id).first()
    contract_info = {"id": contract.id, "contract_no": contract.contract_no, "name": contract.name} if contract else None
    
    reconciled_by = None
    if payment.reconciled_by:
        user = db.query(User).filter(User.id == payment.reconciled_by).first()
        if user:
            reconciled_by = {"id": user.id, "real_name": user.real_name}
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": payment.id,
            "payment_no": payment.payment_no,
            "payment_date": payment.payment_date,
            "payment_type": payment.payment_type,
            "amount": float(payment.amount),
            "currency": payment.currency,
            "payment_method": payment.payment_method,
            "transaction_no": payment.transaction_no,
            "bank_account": payment.bank_account,
            "payer_name": payment.payer_name,
            "payer_account": payment.payer_account,
            "invoice_no": payment.invoice_no,
            "invoice_date": payment.invoice_date,
            "reconciliation_status": payment.reconciliation_status,
            "reconciled_at": payment.reconciled_at,
            "reconciled_by": reconciled_by,
            "reconciliation_remark": payment.reconciliation_remark,
            "remark": payment.remark,
            "customer": customer_info,
            "contract": contract_info,
            "created_at": payment.created_at
        }
    }


@router.put("/{payment_id}", response_model=dict)
async def update_payment(
    payment_id: int,
    data: PaymentUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新收款记录"""
    payment = db.query(Payment).filter(
        Payment.id == payment_id,
        Payment.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'payment', payment, '收款单')
    
    if not payment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="收款记录不存在"
        )
    
    # 已核对的收款不能修改
    if payment.reconciliation_status == "confirmed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="已核对的收款记录不能修改"
        )
    
    # 更新字段
    update_data = data.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        if value is not None:
            setattr(payment, field, value)
    
    payment.updated_at = datetime.now()
    
    db.commit()
    db.refresh(payment)
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": payment.id,
            "updated_at": payment.updated_at
        }
    }


@router.delete("/{payment_id}", response_model=dict)
async def delete_payment(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除收款记录"""
    payment = db.query(Payment).filter(
        Payment.id == payment_id,
        Payment.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'payment', payment, '收款单')
    
    if not payment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="收款记录不存在"
        )
    
    # 已核对的收款不能删除
    if payment.reconciliation_status == "confirmed":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="已核对的收款记录不能删除"
        )
    
    payment.is_deleted = 1
    payment.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }


@router.put("/{payment_id}/reconcile", response_model=dict)
async def reconcile_payment(
    payment_id: int,
    data: ReconcileRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """核对收款记录"""
    payment = db.query(Payment).filter(
        Payment.id == payment_id,
        Payment.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'payment', payment, '收款单')
    
    if not payment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="收款记录不存在"
        )
    
    payment.reconciliation_status = data.status
    payment.reconciled_at = datetime.now()
    payment.reconciled_by = current_user_id
    payment.reconciliation_remark = data.reconciliation_remark
    payment.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "核对成功",
        "data": {
            "id": payment.id,
            "reconciliation_status": payment.reconciliation_status,
            "reconciled_at": payment.reconciled_at
        }
    }


# 收款计划管理
@router.get("/plans/contract/{contract_id}", response_model=dict)
async def get_payment_plans(
    contract_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取合同的收款计划"""
    contract = db.query(Contract).filter(
        Contract.id == contract_id,
        Contract.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'contract', contract, '合同')
    
    if not contract:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="合同不存在"
        )
    
    plans = db.query(PaymentPlan).filter(
        PaymentPlan.contract_id == contract_id,
        PaymentPlan.is_deleted == 0
    ).order_by(PaymentPlan.stage_order).all()
    
    # 统计
    total_planned = db.query(func.sum(PaymentPlan.planned_amount)).filter(
        PaymentPlan.contract_id == contract_id,
        PaymentPlan.is_deleted == 0
    ).scalar() or 0
    
    total_received = db.query(func.sum(PaymentPlan.actual_amount)).filter(
        PaymentPlan.contract_id == contract_id,
        PaymentPlan.is_deleted == 0,
        PaymentPlan.status == "received"
    ).scalar() or 0
    
    items = []
    for plan in plans:
        actual_payment = None
        if plan.actual_payment_id:
            payment = db.query(Payment).filter(Payment.id == plan.actual_payment_id).first()
            if payment:
                actual_payment = {"id": payment.id, "payment_no": payment.payment_no}
        
        items.append({
            "id": plan.id,
            "stage_name": plan.stage_name,
            "stage_order": plan.stage_order,
            "payment_type": plan.payment_type,
            "planned_amount": float(plan.planned_amount),
            "planned_date": plan.planned_date,
            "actual_payment": actual_payment,
            "actual_amount": float(plan.actual_amount) if plan.actual_amount else None,
            "actual_date": plan.actual_date,
            "status": plan.status,
            "remark": plan.remark
        })
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "contract_id": contract_id,
            "contract_amount": float(contract.amount),
            "plans": items,
            "statistics": {
                "total_planned": float(total_planned),
                "total_received": float(total_received),
                "remaining": float(contract.amount) - float(total_received)
            }
        }
    }


@router.post("/plans/contract/{contract_id}", response_model=dict)
async def create_payment_plan(
    contract_id: int,
    data: PaymentPlanCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建收款计划"""
    contract = db.query(Contract).filter(
        Contract.id == contract_id,
        Contract.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'contract', contract, '合同')
    
    if not contract:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="合同不存在"
        )
    
    plan = PaymentPlan(
        contract_id=contract_id,
        stage_name=data.stage_name,
        stage_order=data.stage_order,
        payment_type=data.payment_type,
        trigger_condition=data.trigger_condition,
        planned_amount=data.planned_amount,
        planned_date=data.planned_date,
        share_ratio=data.share_ratio,
        share_base_amount=data.share_base_amount,
        remark=data.remark
    )
    
    db.add(plan)
    db.commit()
    db.refresh(plan)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": plan.id,
            "stage_name": plan.stage_name
        }
    }


# 收款提醒管理
@router.get("/reminders", response_model=dict)
async def get_payment_reminders(
    status: Optional[str] = Query(None, description="状态"),
    type: Optional[str] = Query(None, description="类型"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取收款提醒列表"""
    query = db.query(PaymentReminder).filter(PaymentReminder.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        ids = scope_user_ids(db, me)
        if ids is not None:
            cust_ids = db.query(Customer.id).filter(Customer.owner_id.in_(ids))
            query = query.filter(PaymentReminder.customer_id.in_(cust_ids))
    
    if status:
        query = query.filter(PaymentReminder.status == status)
    if type:
        query = query.filter(PaymentReminder.reminder_type == type)
    
    total = query.count()
    
    # 统计
    pending_count = db.query(func.count(PaymentReminder.id)).filter(
        PaymentReminder.is_deleted == 0,
        PaymentReminder.status == "pending"
    ).scalar()
    
    overdue_count = db.query(func.count(PaymentReminder.id)).filter(
        PaymentReminder.is_deleted == 0,
        PaymentReminder.reminder_type == "overdue"
    ).scalar()
    
    reminders = query.order_by(PaymentReminder.reminder_date).offset((page - 1) * page_size).limit(page_size).all()
    
    items = []
    for reminder in reminders:
        customer = db.query(Customer).filter(Customer.id == reminder.customer_id).first()
        customer_info = {"id": customer.id, "name": customer.name} if customer else None
        
        contract = db.query(Contract).filter(Contract.id == reminder.contract_id).first()
        contract_info = {"id": contract.id, "contract_no": contract.contract_no, "name": contract.name} if contract else None
        
        items.append({
            "id": reminder.id,
            "reminder_type": reminder.reminder_type,
            "planned_date": reminder.planned_date,
            "reminder_date": reminder.reminder_date,
            "amount": float(reminder.amount),
            "days_overdue": reminder.days_overdue,
            "status": reminder.status,
            "customer": customer_info,
            "contract": contract_info,
            "created_at": reminder.created_at
        })
    
    total_pages = (total + page_size - 1) // page_size
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "summary": {
                "pending_count": pending_count,
                "overdue_count": overdue_count
            }
        }
    }
