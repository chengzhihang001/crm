"""
客户扩展路由（主表定稿新增）：
- 联系人子表、客户别名、跨部门协作人、客户 360 概览
- 释放回公海 / 指派 / 改负责人（写流转日志）
- 公海划转：可划转（沉睡）名单、划转申请、审批（超时自动转主管）、催办
"""
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy import func, or_, and_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import (
    ok, num, d, get_me, get_uid, notify, log_op, log_change, get_rule, set_rule, apply_data_scope,
    ensure_in_scope, scope_user_ids,
)
from app.utils.textnorm import norm_text, norm_phone
from app.models.customer import Customer
from app.models.customer_ext import (
    Contact, CustomerAlias, CustomerCollaborator, CustomerAlias as Alias,
)
from app.models.basedata import PoolLog, TransferRequest, Department, Court
from app.models.user import User
from app.models.case import Case, CaseNote
from app.models.service import Service, ServiceTemplate
from app.models.opportunity import Contract
from app.models.payment import Payment
from app.models.follow_record import FollowRecord
from app.models.finance_ext import PaymentAllocation
from app.models.referral import Referral
from app.models.basedata import Partner, Channel, LegalEntity, BusinessLine
from app.models.customer_ext import Attachment

router = APIRouter()       # -> /customers
pool_router = APIRouter()  # -> /pool


def _user_name(db, uid):
    if not uid:
        return ''
    u = db.query(User).filter(User.id == uid).first()
    return (u.real_name or u.username) if u else ''


def _uid_user(db, uid):
    return db.query(User).filter(User.id == uid).first()


def _get_customer(db, cid, user=None):
    c = db.query(Customer).filter(Customer.id == cid, Customer.is_deleted == 0).first()
    if not c:
        raise HTTPException(404, "客户不存在")
    if user is not None:
        ensure_in_scope(db, user, 'customer', c, '客户')
    return c


# ============================ 联系人 ============================
@router.get("/{customer_id}/contacts", response_model=dict)
async def list_contacts(customer_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    _get_customer(db, customer_id, _uid_user(db, uid))
    rows = db.query(Contact).filter(Contact.customer_id == customer_id, Contact.is_deleted == 0) \
        .order_by(Contact.is_primary.desc(), Contact.id.asc()).all()
    items = []
    for r in rows:
        items.append({
            "id": r.id, "customer_id": r.customer_id, "name": r.name, "position": r.position,
            "phone": r.phone, "wechat": r.wechat, "email": r.email, "is_primary": r.is_primary,
            "remark": r.remark, "extra_json": r.extra_json, "created_at": d(r.created_at),
        })
    return ok(items)


@router.post("/{customer_id}/contacts", response_model=dict)
async def create_contact(customer_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    c = _get_customer(db, customer_id, me)
    if not data.get('name'):
        raise HTTPException(400, "联系人姓名不能为空")
    is_primary = 1 if data.get('is_primary') else 0
    if is_primary:
        db.query(Contact).filter(Contact.customer_id == customer_id, Contact.is_deleted == 0) \
            .update({Contact.is_primary: 0})
    obj = Contact(
        customer_id=customer_id, name=data['name'], position=data.get('position'),
        phone=data.get('phone'), wechat=data.get('wechat'), email=data.get('email'),
        is_primary=is_primary, remark=data.get('remark'), extra_json=data.get('extra_json'),
        created_by=me.id,
    )
    db.add(obj)
    db.flush()
    if is_primary or not db.query(Contact).filter(Contact.customer_id == customer_id, Contact.is_deleted == 0, Contact.id != obj.id).first():
        if not c.contact_name or is_primary:
            c.contact_name = obj.name
            c.contact_phone = obj.phone
            c.contact_email = obj.email
    db.commit()
    db.refresh(obj)
    return ok({"id": obj.id, "name": obj.name}, "创建成功")


@router.put("/contacts/{contact_id}", response_model=dict)
async def update_contact(contact_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Contact).filter(Contact.id == contact_id, Contact.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "联系人不存在")
    ensure_in_scope(db, me, 'contact', obj, '联系人')
    for k in ('name', 'position', 'phone', 'wechat', 'email', 'is_primary', 'remark', 'extra_json'):
        if k in data:
            setattr(obj, k, data[k])
    if data.get('is_primary'):
        db.query(Contact).filter(Contact.customer_id == obj.customer_id, Contact.is_deleted == 0,
                                 Contact.id != obj.id).update({Contact.is_primary: 0})
    db.commit()
    return ok({"id": obj.id}, "更新成功")


@router.delete("/contacts/{contact_id}", response_model=dict)
async def delete_contact(contact_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Contact).filter(Contact.id == contact_id, Contact.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "联系人不存在")
    ensure_in_scope(db, me, 'contact', obj, '联系人')
    obj.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


# ============================ 别名 ============================
@router.get("/{customer_id}/aliases", response_model=dict)
async def list_aliases(customer_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    _get_customer(db, customer_id, _uid_user(db, uid))
    rows = db.query(CustomerAlias).filter(CustomerAlias.customer_id == customer_id,
                                          CustomerAlias.is_deleted == 0).order_by(CustomerAlias.id).all()
    return ok([{"id": r.id, "alias": r.alias, "source": r.source, "created_at": d(r.created_at)} for r in rows])


@router.post("/{customer_id}/aliases", response_model=dict)
async def create_alias(customer_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    _get_customer(db, customer_id, me)
    alias = (data.get('alias') or '').strip()
    if not alias:
        raise HTTPException(400, "别名不能为空")
    na = norm_text(alias)
    exist = db.query(CustomerAlias).filter(CustomerAlias.customer_id == customer_id, CustomerAlias.norm_alias == na,
                                           CustomerAlias.is_deleted == 0).first()
    if exist:
        return ok({"id": exist.id}, "别名已存在")
    obj = CustomerAlias(customer_id=customer_id, alias=alias, norm_alias=na, source='manual', created_by=me.id)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return ok({"id": obj.id}, "创建成功")


@router.delete("/aliases/{alias_id}", response_model=dict)
async def delete_alias(alias_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(CustomerAlias).filter(CustomerAlias.id == alias_id, CustomerAlias.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "别名不存在")
    ensure_in_scope(db, me, 'alias', obj, '客户别名')
    obj.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


# ============================ 跨部门协作人 ============================
@router.get("/{customer_id}/collaborators", response_model=dict)
async def list_collaborators(customer_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    _get_customer(db, customer_id, _uid_user(db, uid))
    rows = db.query(CustomerCollaborator).filter(
        CustomerCollaborator.customer_id == customer_id,
        CustomerCollaborator.status == 1
    ).order_by(CustomerCollaborator.id).all()
    items = []
    for r in rows:
        u = db.query(User).filter(User.id == r.user_id).first()
        dept = db.query(Department).filter(Department.id == (u.dept_id if u else r.dept_id)).first()
        items.append({
            "id": r.id, "user_id": r.user_id,
            "user_name": (u.real_name or u.username) if u else f"用户{r.user_id}",
            "department": dept.name if dept else (u.department if u else ''),
            "created_at": d(r.created_at),
            "added_by_name": _user_name(db, r.added_by),
        })
    return ok(items)


@router.post("/{customer_id}/collaborators", response_model=dict)
async def add_collaborator(customer_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    c = _get_customer(db, customer_id, me)
    user_id = data.get('user_id')
    if not user_id:
        raise HTTPException(400, "请选择协作人")
    u = db.query(User).filter(User.id == user_id, User.is_deleted == 0).first()
    if not u:
        raise HTTPException(404, "用户不存在")
    exist = db.query(CustomerCollaborator).filter(
        CustomerCollaborator.customer_id == customer_id, CustomerCollaborator.user_id == user_id
    ).first()
    if exist and exist.status == 1:
        return ok({"id": exist.id}, "该用户已是协作人")
    if exist:
        exist.status = 1
        exist.removed_at = None
        exist.added_by = me.id
        exist.dept_id = u.dept_id
        db.commit()
        return ok({"id": exist.id}, "已重新加入协作")
    obj = CustomerCollaborator(customer_id=customer_id, user_id=user_id, dept_id=u.dept_id,
                               added_by=me.id, status=1)
    db.add(obj)
    db.flush()
    notify(db, user_id, 'system', f"你被添加为协作人：{c.name}",
           f"{me.real_name or me.username} 将你添加为客户协作人，可查看并跟进该客户。",
           'customer', customer_id)
    db.commit()
    db.refresh(obj)
    return ok({"id": obj.id}, "添加成功")


@router.delete("/collaborators/{collab_id}", response_model=dict)
async def remove_collaborator(collab_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(CustomerCollaborator).filter(CustomerCollaborator.id == collab_id).first()
    if not obj:
        raise HTTPException(404, "协作关系不存在")
    ensure_in_scope(db, me, 'collaborator', obj, '协作关系')
    obj.status = 0
    obj.removed_at = datetime.now()
    db.commit()
    return ok(None, "已移除协作")


# ============================ 客户 360 概览 ============================
@router.get("/{customer_id}/overview", response_model=dict)
async def customer_overview(customer_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    c = _get_customer(db, customer_id, _uid_user(db, uid))
    owner = db.query(User).filter(User.id == c.owner_id).first() if c.owner_id else None
    channel = db.query(Channel).filter(Channel.id == c.channel_id).first() if c.channel_id else None
    dept = db.query(Department).filter(Department.id == c.department_id).first() if c.department_id else None

    def u_name(uid_):
        return _user_name(db, uid_)

    follows = []
    for f in db.query(FollowRecord).filter(FollowRecord.customer_id == customer_id, FollowRecord.is_deleted == 0) \
            .order_by(FollowRecord.created_at.desc()).limit(30).all():
        follows.append({
            "id": f.id, "follow_type": f.follow_type, "follow_content": f.follow_content,
            "follow_result": f.follow_result, "next_follow_at": d(f.next_follow_at),
            "next_follow_content": f.next_follow_content, "is_valid": f.is_valid,
            "invalid_reason": f.invalid_reason, "creator_name": u_name(f.created_by),
            "created_at": d(f.created_at),
        })

    cases = []
    case_ids = [x[0] for x in db.query(Case.id).filter(Case.customer_id == customer_id, Case.is_deleted == 0).all()]
    for cs in db.query(Case).filter(Case.customer_id == customer_id, Case.is_deleted == 0) \
            .order_by(Case.id.desc()).limit(50).all():
        cases.append({
            "id": cs.id, "customer_name": cs.customer_name, "debtor_name": cs.debtor_name,
            "debt_amount": num(cs.debt_amount), "court": cs.court, "case_no": cs.case_no,
            "service_result": cs.service_result, "service_id": cs.service_id,
            "repaid_amount": num(cs.repaid_amount), "filing_progress": cs.filing_progress,
        })

    services = []
    for s in db.query(Service).filter(Service.customer_id == customer_id, Service.is_deleted == 0) \
            .order_by(Service.id.desc()).limit(50).all():
        services.append({
            "id": s.id, "service_no": s.service_no, "name": s.name, "type": s.type,
            "status": s.status, "cost": num(s.cost), "paid_amount": num(s.paid_amount),
            "progress": s.progress, "owner_name": u_name(s.owner_id), "start_date": d(s.start_date),
        })

    contracts = []
    for ct in db.query(Contract).filter(Contract.customer_id == customer_id, Contract.is_deleted == 0) \
            .order_by(Contract.id.desc()).limit(50).all():
        contracts.append({
            "id": ct.id, "contract_no": ct.contract_no, "name": ct.name, "type": ct.type,
            "amount": num(ct.amount), "status": ct.status, "direction": ct.direction,
            "contract_kind": ct.contract_kind, "sign_date": d(ct.sign_date),
        })

    payments = []
    for p in db.query(Payment).filter(Payment.customer_id == customer_id, Payment.is_deleted == 0) \
            .order_by(Payment.payment_date.desc()).limit(50).all():
        payments.append({
            "id": p.id, "payment_no": p.payment_no, "amount": num(p.amount),
            "payment_date": d(p.payment_date), "payment_type": p.payment_type,
            "payment_kind": p.payment_kind, "payment_method": p.payment_method,
            "reconciliation_status": p.reconciliation_status,
        })

    referrals = []
    for rf in db.query(Referral).filter(Referral.customer_id == customer_id, Referral.is_deleted == 0).all():
        if rf.referrer_type == 'partner':
            pr = db.query(Partner).filter(Partner.id == rf.referrer_id).first()
            rname = pr.name if pr else f"合作方{rf.referrer_id}"
        elif rf.referrer_type == 'customer':
            rc = db.query(Customer).filter(Customer.id == rf.referrer_id).first()
            rname = rc.name if rc else f"客户{rf.referrer_id}"
        else:
            rc = db.query(Contact).filter(Contact.id == rf.referrer_id).first()
            rname = rc.name if rc else f"联系人{rf.referrer_id}"
        referrals.append({
            "id": rf.id, "referrer_type": rf.referrer_type, "referrer_id": rf.referrer_id,
            "referrer_name": rname, "share_ratio": num(rf.share_ratio), "status": rf.status,
            "valid_until": d(rf.valid_until), "is_primary": rf.is_primary, "remark": rf.remark,
        })

    from app.api.v1.attachments import build_signed_upload_url
    attachments = [{
        "id": a.id, "file_name": a.file_name, "file_url": build_signed_upload_url(a.file_url),
        "file_size": a.file_size,
        "entity_type": a.entity_type, "entity_id": a.entity_id, "created_at": d(a.created_at),
    } for a in db.query(Attachment).filter(Attachment.entity_type == 'customer',
                                           Attachment.entity_id == customer_id,
                                           Attachment.is_deleted == 0).order_by(Attachment.id.desc()).all()]

    contacts = db.query(Contact).filter(Contact.customer_id == customer_id, Contact.is_deleted == 0).all()
    aliases = db.query(CustomerAlias).filter(CustomerAlias.customer_id == customer_id, CustomerAlias.is_deleted == 0).all()
    collabs = db.query(CustomerCollaborator).filter(CustomerCollaborator.customer_id == customer_id,
                                                    CustomerCollaborator.status == 1).all()

    return ok({
        "customer": {
            "id": c.id, "customer_no": c.customer_no, "name": c.name, "type": c.type, "level": c.level,
            "status": c.status, "source": c.source, "channel_id": c.channel_id,
            "channel_name": channel.name if channel else None,
            "department_id": c.department_id, "department_name": dept.name if dept else None,
            "contact_name": c.contact_name, "contact_phone": c.contact_phone,
            "contact_email": c.contact_email, "address": c.address, "industry": c.industry,
            "scale": c.scale, "remark": c.remark, "is_in_pool": c.is_in_pool,
            "pool_reason": c.pool_reason, "pool_entered_at": d(c.pool_entered_at),
            "last_follow_at": d(c.last_follow_at), "next_follow_at": d(c.next_follow_at),
            "first_deal_at": d(c.first_deal_at), "extra_json": c.extra_json,
            "owner_id": c.owner_id, "owner_name": (owner.real_name or owner.username) if owner else None,
            "created_at": d(c.created_at),
        },
        "contacts": [{"id": x.id, "name": x.name, "position": x.position, "phone": x.phone,
                      "wechat": x.wechat, "email": x.email, "is_primary": x.is_primary, "remark": x.remark}
                     for x in contacts],
        "aliases": [{"id": x.id, "alias": x.alias, "source": x.source} for x in aliases],
        "collaborators": [{"id": x.id, "user_id": x.user_id, "user_name": _user_name(db, x.user_id),
                           "department": (db.query(Department).filter(Department.id == x.dept_id).first().name
                                          if x.dept_id and db.query(Department).filter(Department.id == x.dept_id).first() else '')}
                          for x in collabs],
        "referrals": referrals,
        "follows": follows,
        "cases": cases,
        "services": services,
        "contracts": contracts,
        "payments": payments,
        "attachments": attachments,
    })


# ============================ 流转：释放 / 指派 / 改负责人 ============================
@router.post("/{customer_id}/release", response_model=dict)
async def release_customer(customer_id: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                           me: User = Depends(get_me)):
    c = _get_customer(db, customer_id, me)
    if c.is_in_pool:
        raise HTTPException(400, "客户已在公海")
    old_owner = c.owner_id
    c.is_in_pool = 1
    c.owner_id = None
    c.pool_reason = 'manual'
    c.pool_entered_at = datetime.now()
    c.updated_by = me.id
    c.updated_at = datetime.now()
    db.add(PoolLog(customer_id=c.id, action='release', from_owner_id=old_owner, to_owner_id=None,
                   reason=data.get('reason') or 'manual', operator_id=me.id, remark=data.get('remark')))
    log_change(
        db, me.id, 'customers', 'UPDATE',
        f"释放客户回公海：{c.name}（ID {c.id}）",
        before={'owner': _user_name(db, old_owner), 'is_in_pool': 0},
        after={'owner': None, 'is_in_pool': 1},
        labels={'owner': '原负责人', 'is_in_pool': '是否公海'},
    )
    db.commit()
    return ok({"id": c.id}, "已释放回公海")


@router.post("/{customer_id}/assign", response_model=dict)
async def assign_customer(customer_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    c = _get_customer(db, customer_id, me)
    owner_id = data.get('owner_id')
    owner = db.query(User).filter(User.id == owner_id, User.is_deleted == 0).first()
    if not owner:
        raise HTTPException(404, "接收人不存在")
    old_owner = c.owner_id
    old_in_pool = c.is_in_pool
    c.owner_id = owner.id
    c.is_in_pool = 0
    c.pool_reason = None
    c.department_id = owner.dept_id or c.department_id
    c.updated_by = me.id
    c.updated_at = datetime.now()
    db.add(PoolLog(customer_id=c.id, action='assign', from_owner_id=old_owner, to_owner_id=owner.id,
                   reason=data.get('reason') or 'assign', operator_id=me.id, remark=data.get('remark')))
    notify(db, owner.id, 'system', f"客户指派给你：{c.name}",
           f"{me.real_name or me.username} 将客户 {c.name} 指派给你，请及时跟进。", 'customer', c.id)
    log_change(
        db, me.id, 'customers', 'UPDATE',
        f"指派客户负责人：{c.name}（ID {c.id}）",
        before={'owner': _user_name(db, old_owner), 'is_in_pool': old_in_pool},
        after={'owner': _user_name(db, owner.id), 'is_in_pool': 0},
        labels={'owner': '负责人', 'is_in_pool': '是否公海'},
    )
    db.commit()
    return ok({"id": c.id, "owner_id": owner.id}, "指派成功")


@router.post("/{customer_id}/change-owner", response_model=dict)
async def change_owner(customer_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    c = _get_customer(db, customer_id, me)
    owner_id = data.get('owner_id')
    owner = db.query(User).filter(User.id == owner_id, User.is_deleted == 0).first()
    if not owner:
        raise HTTPException(404, "新负责人不存在")
    old_owner = c.owner_id
    if old_owner == owner.id:
        raise HTTPException(400, "新负责人与原负责人相同")
    c.owner_id = owner.id
    c.department_id = owner.dept_id or c.department_id
    c.updated_by = me.id
    c.updated_at = datetime.now()
    db.add(PoolLog(customer_id=c.id, action='change_owner', from_owner_id=old_owner, to_owner_id=owner.id,
                   reason=data.get('reason') or 'manual', operator_id=me.id, remark=data.get('remark')))
    notify(db, owner.id, 'system', f"客户负责人变更：{c.name}",
           f"{me.real_name or me.username} 将客户 {c.name} 转交给你跟进。", 'customer', c.id)
    log_change(
        db, me.id, 'customers', 'UPDATE',
        f"变更客户负责人：{c.name}（ID {c.id}）",
        before={'owner': _user_name(db, old_owner)},
        after={'owner': _user_name(db, owner.id)},
        labels={'owner': '负责人'},
    )
    db.commit()
    return ok({"id": c.id, "owner_id": owner.id}, "变更成功")


@router.get("/{customer_id}/pool-logs", response_model=dict)
async def customer_pool_logs(customer_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    _get_customer(db, customer_id, _uid_user(db, uid))
    rows = db.query(PoolLog).filter(PoolLog.customer_id == customer_id).order_by(PoolLog.id.desc()).all()
    return ok([{
        "id": r.id, "action": r.action, "from_owner_name": _user_name(db, r.from_owner_id),
        "to_owner_name": _user_name(db, r.to_owner_id), "reason": r.reason,
        "operator_name": _user_name(db, r.operator_id), "remark": r.remark, "created_at": d(r.created_at),
    } for r in rows])


# ============================ 公海：可划转名单 & 划转申请 ============================
def _last_valid_activity(db, c):
    """最近一次有效跟进（客户跟进 或 名下案件跟进），返回 datetime 或 None"""
    f = db.query(func.max(FollowRecord.created_at)).filter(
        FollowRecord.customer_id == c.id, FollowRecord.is_deleted == 0, FollowRecord.is_valid == 1
    ).scalar()
    sub_ids = [x[0] for x in db.query(Case.id).filter(Case.customer_id == c.id, Case.is_deleted == 0).all()]
    n = None
    if sub_ids:
        n = db.query(func.max(CaseNote.created_at)).filter(
            CaseNote.case_id.in_(sub_ids), CaseNote.is_deleted == 0, CaseNote.is_valid == 1
        ).scalar()
    candidates = [x for x in (f, n, c.last_follow_at) if x]
    return max(candidates) if candidates else None


def _escalate_requests(db):
    """待审批超过 rule(owner_approve_hours) 小时 → 自动转主管（申请人的部门负责人，否则超管）"""
    hours = get_rule(db, 'owner_approve_hours', 24)
    deadline = datetime.now() - timedelta(hours=hours or 24)
    pendings = db.query(TransferRequest).filter(
        TransferRequest.status == 'pending', TransferRequest.is_deleted == 0,
        TransferRequest.created_at < deadline
    ).all()
    changed = []
    for tr in pendings:
        applicant = db.query(User).filter(User.id == tr.applicant_id).first()
        target = None
        if applicant and applicant.dept_id:
            dept = db.query(Department).filter(Department.id == applicant.dept_id).first()
            if dept and dept.leader_id and dept.leader_id != applicant.id:
                target = dept.leader_id
        if not target:
            admin = db.query(User).filter(User.is_superuser == 1, User.is_deleted == 0).order_by(User.id).first()
            target = admin.id if admin else None
        tr.status = 'escalated'
        tr.handler_id = target
        tr.escalated_at = datetime.now()
        if target:
            notify(db, target, 'transfer', f"划转申请超时已转你审批（{tr.id}）",
                   f"原负责人 {hours} 小时内未处理，系统自动转主管审批。", 'transfer_request', tr.id)
        changed.append(tr.id)
    if changed:
        db.commit()
    return changed


@pool_router.get("", response_model=dict)
@pool_router.get("/list", response_model=dict)
async def list_pool_customers(
    keyword: Optional[str] = Query(None, description="客户名称/联系人/电话关键词"),
    type: Optional[str] = Query(None, description="客户类型"),
    level: Optional[str] = Query(None, description="客户等级"),
    pool_group: Optional[str] = Query(None, description="所属公海分组"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """获取公海池客户分页列表（支持公海分组过滤，不影响原有划转接口结构）。

    Args:
        keyword: 可选关键词，匹配客户名称、联系人或联系电话。
        type: 可选客户类型。
        level: 可选客户等级。
        pool_group: 可选公海分组（存于 extra_json.pool_group）。
        page: 页码。
        page_size: 每页条数。
        db: 数据库会话。
        me: 当前登录用户。

    Returns:
        dict: 标准分页响应，items 含 pool_group 与 pool_reason。
    """
    q = db.query(Customer).filter(Customer.is_deleted == 0, Customer.is_in_pool == 1)
    if keyword:
        q = q.filter(or_(
            Customer.name.contains(keyword),
            Customer.contact_name.contains(keyword),
            Customer.contact_phone.contains(keyword),
        ))
    if type:
        q = q.filter(Customer.type == type)
    if level:
        q = q.filter(Customer.level == level)
    if pool_group:
        q = q.filter(Customer.extra_json["pool_group"].as_string() == pool_group)

    total = q.count()
    rows = q.order_by(Customer.pool_entered_at.desc(), Customer.id.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()
    items = []
    for c in rows:
        extra = c.extra_json or {}
        items.append({
            "id": c.id, "customer_no": c.customer_no, "name": c.name,
            "contact_name": c.contact_name, "contact_phone": c.contact_phone,
            "contact_email": c.contact_email, "type": c.type, "level": c.level,
            "status": c.status, "source": c.source, "is_in_pool": c.is_in_pool,
            "pool_reason": c.pool_reason, "pool_group": extra.get("pool_group"),
            "extra_json": extra, "pool_entered_at": d(c.pool_entered_at),
            "last_follow_at": d(c.last_follow_at), "next_follow_at": d(c.next_follow_at),
            "created_at": d(c.created_at),
            "tags": [{"id": t.id, "name": t.name, "color": t.color} for t in (c.tags or [])],
        })
    return ok({
        "items": items, "total": total, "page": page, "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size if page_size else 0,
    }, "查询成功")


@pool_router.get("/dormant", response_model=dict)
async def dormant_candidates(db: Session = Depends(get_db), me: User = Depends(get_me)):
    """可划转名单：在库客户（有负责人）超过 N 天无有效跟进"""
    _escalate_requests(db)
    threshold = get_rule(db, 'dormant_days_before_transfer', 30)
    protect_days = get_rule(db, 'claim_protect_days', 15)
    q = db.query(Customer).filter(Customer.is_deleted == 0, Customer.is_in_pool == 0, Customer.owner_id.isnot(None))
    q = apply_data_scope(q, Customer, me)
    items = []
    now = datetime.now()
    pending = {r.customer_id: r for r in db.query(TransferRequest).filter(
        TransferRequest.status.in_(['pending', 'escalated']), TransferRequest.is_deleted == 0).all()}
    for c in q.all():
        last = _last_valid_activity(db, c)
        base = last or c.created_at
        days = (now - base).days if base else 999
        eligible = days >= threshold
        # 认领保护期：最近认领未满保护期不进名单
        last_claim = db.query(PoolLog).filter(PoolLog.customer_id == c.id, PoolLog.action == 'claim') \
            .order_by(PoolLog.id.desc()).first()
        in_protect = bool(last_claim and last_claim.created_at and (now - last_claim.created_at).days < protect_days)
        if in_protect:
            eligible = False
        if not eligible and c.id not in pending:
            continue
        pr = pending.get(c.id)
        items.append({
            "customer_id": c.id, "customer_name": c.name, "customer_no": c.customer_no,
            "owner_id": c.owner_id, "owner_name": _user_name(db, c.owner_id),
            "created_at": d(c.created_at), "last_follow_at": d(last), "days_since_follow": days,
            "eligible": eligible, "in_protect": in_protect,
            "pending_request_id": pr.id if pr else None,
            "pending_status": pr.status if pr else None,
            "pending_applicant": _user_name(db, pr.applicant_id) if pr else None,
        })
    items.sort(key=lambda x: -x["days_since_follow"])
    return ok({"threshold_days": threshold, "items": items})


# ============================ 超期未跟进公海回收 ============================
RECYCLE_DAYS_RULE_KEY = 'recycle_no_follow_days'


def _can_edit_recycle_rule(db: Session, me: User) -> bool:
    """判断用户是否有权修改全局回收天数规则（超管或全部数据范围角色）。"""
    return bool(me.is_superuser or scope_user_ids(db, me) is None)


def _recycle_candidate_query(db: Session, me: User, days: int):
    """构建超期未跟进公海回收候选查询。

    口径：在库且有负责人、未删除、非成交客户；按 COALESCE(last_follow_at, created_at)
    计算最后活跃时间，早于当前时间往前推 days 天即为超期。自动排除认领保护期内客户，
    并按当前用户数据范围过滤，确保普通销售只能处理自己权限内的客户。

    Args:
        db: 数据库会话。
        me: 当前登录用户。
        days: 超期天数阈值。

    Returns:
        Query: 符合条件的客户查询对象。
    """
    days = max(1, int(days or 30))
    now = datetime.now()
    cutoff = now - timedelta(days=days)
    q = db.query(Customer).filter(
        Customer.is_deleted == 0,
        Customer.is_in_pool == 0,
        Customer.owner_id.isnot(None),
        Customer.status != 'deal',
        or_(
            and_(Customer.last_follow_at.isnot(None), Customer.last_follow_at <= cutoff),
            and_(Customer.last_follow_at.is_(None), Customer.created_at <= cutoff),
        ),
    )
    protect_days = get_rule(db, 'claim_protect_days', 15)
    if protect_days and protect_days > 0:
        protect_since = now - timedelta(days=protect_days)
        sub_q = db.query(PoolLog.customer_id).filter(
            PoolLog.action == 'claim',
            PoolLog.created_at >= protect_since,
            PoolLog.customer_id.isnot(None),
        ).distinct()
        q = q.filter(~Customer.id.in_(sub_q))
    return apply_data_scope(q, Customer, me)


def _recycle_rule_payload(db: Session, me: User) -> dict:
    """组装回收规则配置返回体。"""
    return {
        "days": get_rule(db, RECYCLE_DAYS_RULE_KEY, 30),
        "protect_days": get_rule(db, 'claim_protect_days', 15),
        "min_days": 7,
        "max_days": 180,
        "can_edit_rule": _can_edit_recycle_rule(db, me),
    }


@pool_router.get("/recycle-rule", response_model=dict)
async def get_recycle_rule(db: Session = Depends(get_db), me: User = Depends(get_me)) -> dict:
    """查询基于最近跟进时间的公海回收规则配置。"""
    return ok(_recycle_rule_payload(db, me))


@pool_router.put("/recycle-rule", response_model=dict)
async def update_recycle_rule(
    data: dict = Body(...),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """保存公海回收超期天数规则（仅超管或全数据范围角色可改）。"""
    if not _can_edit_recycle_rule(db, me):
        raise HTTPException(403, "仅管理员可修改全局回收规则")
    try:
        days = int(data.get('days'))
    except (TypeError, ValueError):
        raise HTTPException(400, "回收天数必须为整数")
    if days < 7 or days > 180:
        raise HTTPException(400, "回收天数须在 7 至 180 天之间")
    before = get_rule(db, RECYCLE_DAYS_RULE_KEY, 30)
    set_rule(db, RECYCLE_DAYS_RULE_KEY, days, me.id)
    log_change(
        db, me.id, 'customers', 'UPDATE',
        f"修改公海超期回收规则：{before} 天 -> {days} 天",
        before={'recycle_no_follow_days': before},
        after={'recycle_no_follow_days': days},
    )
    db.commit()
    return ok(_recycle_rule_payload(db, me), "回收规则已保存")


@pool_router.get("/recycle-candidates", response_model=dict)
async def list_recycle_candidates(
    days: Optional[int] = Query(None, ge=7, le=180, description="超期天数（默认取已保存规则）"),
    limit: int = Query(500, ge=1, le=2000, description="预览条数上限"),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """预览超期未跟进的回收候选客户（只读预览，不修改任何客户归属）。"""
    eff_days = int(days) if days else get_rule(db, RECYCLE_DAYS_RULE_KEY, 30)
    q = _recycle_candidate_query(db, me, eff_days).order_by(
        func.coalesce(Customer.last_follow_at, Customer.created_at).asc(),
        Customer.id.asc(),
    )
    total = q.count()
    rows = q.limit(limit).all()
    owner_ids = {c.owner_id for c in rows if c.owner_id}
    owner_map = {}
    if owner_ids:
        owner_map = {
            u.id: (u.real_name or u.username)
            for u in db.query(User).filter(User.id.in_(owner_ids)).all()
        }
    now = datetime.now()
    items = []
    for c in rows:
        base = c.last_follow_at or c.created_at
        items.append({
            "id": c.id,
            "customer_no": c.customer_no,
            "name": c.name,
            "owner_id": c.owner_id,
            "owner_name": owner_map.get(c.owner_id),
            "status": c.status,
            "last_follow_at": d(c.last_follow_at),
            "days_since_follow": (now - base).days if base else None,
            "next_follow_at": d(c.next_follow_at),
            "created_at": d(c.created_at),
        })
    return ok({"days": eff_days, "total": total, "items": items})


@pool_router.post("/recycle-execute", response_model=dict)
async def execute_recycle(
    data: dict = Body(...),
    db: Session = Depends(get_db),
    me: User = Depends(get_me),
) -> dict:
    """执行公海回收：将明确指定且复核仍符合条件的客户释放回公海（pool_reason=no_follow）。

    Args:
        data: 包含 customer_ids（待回收客户 ID 列表，必填非空）与 days（复核用天数阈值）。
        db: 数据库会话。
        me: 当前登录用户。

    Returns:
        dict: 实际回收数量与跳过数量。
    """
    raw_ids = data.get('customer_ids') if isinstance(data, dict) else None
    if not isinstance(raw_ids, list) or not raw_ids:
        raise HTTPException(400, "请指定要回收的客户列表")
    try:
        id_set = {int(x) for x in raw_ids if x is not None}
    except (TypeError, ValueError):
        raise HTTPException(400, "客户 ID 格式不正确")
    if len(id_set) > 2000:
        raise HTTPException(400, "单次回收最多 2000 个客户")
    try:
        eff_days = int(data.get('days')) if data.get('days') else get_rule(db, RECYCLE_DAYS_RULE_KEY, 30)
    except (TypeError, ValueError):
        raise HTTPException(400, "回收天数格式不正确")
    if eff_days < 7 or eff_days > 180:
        eff_days = get_rule(db, RECYCLE_DAYS_RULE_KEY, 30)

    # 行锁读取，避免两名管理员并发回收同一客户时产生重复流转日志与重复通知
    valid_rows = _recycle_candidate_query(db, me, eff_days).filter(
        Customer.id.in_(id_set)).with_for_update().all()
    now = datetime.now()
    recycled = 0
    for c in valid_rows:
        old_owner = c.owner_id
        c.is_in_pool = 1
        c.owner_id = None
        c.pool_reason = 'no_follow'
        c.pool_entered_at = now
        c.updated_by = me.id
        c.updated_at = now
        db.add(PoolLog(
            customer_id=c.id, action='release', from_owner_id=old_owner, to_owner_id=None,
            reason='no_follow', operator_id=me.id, remark=f"超过{eff_days}天未跟进回收到公海",
        ))
        log_change(
            db, me.id, 'customers', 'UPDATE',
            f"超期未跟进回收入公海：{c.name}（ID {c.id}）",
            before={'owner_id': old_owner, 'is_in_pool': 0},
            after={'owner_id': None, 'is_in_pool': 1, 'pool_reason': 'no_follow'},
        )
        if old_owner:
            notify(
                db, old_owner, 'system', f"客户超期未跟进已入公海：{c.name}",
                f"客户 {c.name} 超过 {eff_days} 天未跟进，已回收到公海池。",
                'customer', c.id,
            )
        recycled += 1
    db.commit()
    return ok({"recycled": recycled, "skipped": len(id_set) - recycled}, f"已回收 {recycled} 个客户到公海")


@pool_router.post("/transfer-requests", response_model=dict)
async def create_transfer_request(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    cid = data.get('customer_id')
    c = db.query(Customer).filter(Customer.id == cid, Customer.is_deleted == 0).first()
    if not c:
        raise HTTPException(404, "客户不存在")
    ensure_in_scope(db, me, 'customer', c, '客户')
    if c.is_in_pool or not c.owner_id:
        raise HTTPException(400, "该客户在公海或无负责人，直接认领/指派即可")
    if c.owner_id == me.id:
        raise HTTPException(400, "不能向自己申请划转")
    exist = db.query(TransferRequest).filter(
        TransferRequest.customer_id == cid, TransferRequest.status.in_(['pending', 'escalated']),
        TransferRequest.is_deleted == 0
    ).first()
    if exist:
        raise HTTPException(409, f"该客户已有待处理的划转申请（#{exist.id}）")
    _escalate_requests(db)
    tr = TransferRequest(customer_id=cid, applicant_id=me.id, from_owner_id=c.owner_id,
                         reason=data.get('reason') or '', status='pending', handler_id=c.owner_id)
    db.add(tr)
    db.flush()
    notify(db, c.owner_id, 'transfer', f"客户划转申请：{c.name}",
           f"{me.real_name or me.username} 申请划转客户 {c.name}，理由：{data.get('reason') or '无'}。请在 {get_rule(db, 'owner_approve_hours', 24)} 小时内处理。",
           'transfer_request', tr.id)
    db.commit()
    db.refresh(tr)
    return ok({"id": tr.id, "status": tr.status}, "划转申请已提交")


@pool_router.get("/transfer-requests", response_model=dict)
async def list_transfer_requests(status: Optional[str] = Query(None), db: Session = Depends(get_db),
                                 me: User = Depends(get_me)):
    _escalate_requests(db)
    q = db.query(TransferRequest).filter(TransferRequest.is_deleted == 0)
    if status:
        q = q.filter(TransferRequest.status == status)
    rows = q.order_by(TransferRequest.id.desc()).limit(200).all()
    ids = scope_user_ids(db, me)
    if ids is not None:
        rows = [tr for tr in rows if tr.applicant_id in ids or tr.from_owner_id in ids
                or tr.handler_id in ids or tr.handler_id == me.id]
    items = []
    for tr in rows:
        c = db.query(Customer).filter(Customer.id == tr.customer_id).first()
        items.append({
            "id": tr.id, "customer_id": tr.customer_id, "customer_name": c.name if c else '',
            "applicant_id": tr.applicant_id, "applicant_name": _user_name(db, tr.applicant_id),
            "from_owner_id": tr.from_owner_id, "from_owner_name": _user_name(db, tr.from_owner_id),
            "handler_id": tr.handler_id, "handler_name": _user_name(db, tr.handler_id),
            "reason": tr.reason, "status": tr.status, "opinion": tr.opinion,
            "created_at": d(tr.created_at), "handled_at": d(tr.handled_at),
            "escalated_at": d(tr.escalated_at),
            "can_handle": tr.status in ('pending', 'escalated') and (me.is_superuser == 1 or tr.handler_id == me.id),
        })
    return ok(items)


@pool_router.post("/transfer-requests/{req_id}/approve", response_model=dict)
async def approve_transfer(req_id: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                           me: User = Depends(get_me)):
    _escalate_requests(db)
    tr = db.query(TransferRequest).filter(TransferRequest.id == req_id, TransferRequest.is_deleted == 0).first()
    if not tr:
        raise HTTPException(404, "申请不存在")
    if tr.status not in ('pending', 'escalated'):
        raise HTTPException(400, "该申请已处理")
    if not me.is_superuser and tr.handler_id != me.id:
        raise HTTPException(403, "只有当前审批人可审批")
    c = db.query(Customer).filter(Customer.id == tr.customer_id, Customer.is_deleted == 0).first()
    if not c:
        raise HTTPException(404, "客户不存在")
    old_owner = c.owner_id
    c.owner_id = tr.applicant_id
    c.is_in_pool = 0
    applicant = db.query(User).filter(User.id == tr.applicant_id).first()
    if applicant and applicant.dept_id:
        c.department_id = applicant.dept_id
    c.updated_at = datetime.now()
    c.updated_by = me.id
    tr.status = 'approved'
    tr.handler_id = me.id
    tr.handled_at = datetime.now()
    tr.opinion = data.get('opinion') or '同意'
    db.add(PoolLog(customer_id=c.id, action='transfer', from_owner_id=old_owner, to_owner_id=tr.applicant_id,
                   reason='transfer', operator_id=me.id, remark=f"划转申请 #{tr.id} 通过"))
    notify(db, tr.applicant_id, 'transfer', f"划转申请已通过：{c.name}",
           f"{me.real_name or me.username} 已同意将客户 {c.name} 划转给你。", 'customer', c.id)
    if old_owner and old_owner != me.id:
        notify(db, old_owner, 'transfer', f"划转申请已通过：{c.name}",
               f"客户 {c.name} 已划转给 {_user_name(db, tr.applicant_id)}。", 'customer', c.id)
    db.commit()
    return ok({"id": tr.id, "customer_id": c.id, "new_owner_id": c.owner_id}, "已同意划转")


@pool_router.post("/transfer-requests/{req_id}/reject", response_model=dict)
async def reject_transfer(req_id: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                          me: User = Depends(get_me)):
    tr = db.query(TransferRequest).filter(TransferRequest.id == req_id, TransferRequest.is_deleted == 0).first()
    if not tr:
        raise HTTPException(404, "申请不存在")
    if tr.status not in ('pending', 'escalated'):
        raise HTTPException(400, "该申请已处理")
    if not me.is_superuser and tr.handler_id != me.id:
        raise HTTPException(403, "只有当前审批人可审批")
    tr.status = 'rejected'
    tr.handler_id = me.id
    tr.handled_at = datetime.now()
    tr.opinion = data.get('opinion') or '驳回'
    notify(db, tr.applicant_id, 'transfer', f"划转申请被驳回（#{tr.id}）",
           f"意见：{tr.opinion}", 'transfer_request', tr.id)
    db.commit()
    return ok({"id": tr.id, "status": tr.status}, "已驳回")


@pool_router.post("/transfer-requests/{req_id}/cancel", response_model=dict)
async def cancel_transfer(req_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    tr = db.query(TransferRequest).filter(TransferRequest.id == req_id, TransferRequest.is_deleted == 0).first()
    if not tr:
        raise HTTPException(404, "申请不存在")
    if tr.status not in ('pending', 'escalated'):
        raise HTTPException(400, "该申请已处理")
    if tr.applicant_id != me.id and not me.is_superuser:
        raise HTTPException(403, "只有申请人可撤销")
    tr.status = 'cancelled'
    tr.opinion = '申请人撤销'
    db.commit()
    return ok({"id": tr.id, "status": tr.status}, "已撤销")
