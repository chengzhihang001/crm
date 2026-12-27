"""
介绍人体系路由：介绍关系 / 积分等级 / 积分规则 / 积分流水 / 提成规则 / 提成流水（确认→结算）
以及介绍人门户（查看自己介绍客户的成交与提成、积分）
"""
from datetime import datetime, date
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, num, d, parse_date, get_me, get_uid, next_no, log_change
from app.services.commissions import (
    apply_points, referrer_points_total, current_level,
)
from app.services.approval_flow import create_approval
from app.models.referral import (
    Referral, ReferralLevel, PointRule, PointLog, CommissionRule, CommissionLog,
)
from app.models.customer import Customer
from app.models.basedata import Partner, Channel, BusinessLine, LegalEntity
from app.models.opportunity import Contract
from app.models.payment import Payment
from app.models.finance_ext import Payout
from app.models.user import User
from app.models.customer_ext import Contact

router = APIRouter()  # -> /referrals


def _uname(db, uid):
    if not uid:
        return ''
    u = db.query(User).filter(User.id == uid).first()
    return (u.real_name or u.username) if u else ''


def _referrer_name(db, rtype, rid):
    if rtype == 'partner':
        p = db.query(Partner).filter(Partner.id == rid).first()
        return p.name if p else f"合作方#{rid}"
    if rtype == 'customer':
        c = db.query(Customer).filter(Customer.id == rid).first()
        return c.name if c else f"客户#{rid}"
    if rtype == 'contact':
        c = db.query(Contact).filter(Contact.id == rid).first()
        return c.name if c else f"联系人#{rid}"
    return f"{rtype}#{rid}"


def _commission_dict(db, c: CommissionLog):
    cust = db.query(Customer).filter(Customer.id == c.customer_id).first() if c.customer_id else None
    return {
        "id": c.id, "referrer_type": c.referrer_type, "referrer_id": c.referrer_id,
        "referrer_name": _referrer_name(db, c.referrer_type, c.referrer_id),
        "customer_id": c.customer_id, "customer_name": cust.name if cust else None,
        "referral_id": c.referral_id, "contract_id": c.contract_id,
        "payment_id": c.payment_id, "base_amount": num(c.base_amount), "ratio": num(c.ratio),
        "amount": num(c.amount), "log_kind": c.log_kind, "status": c.status,
        "confirmed_at": d(c.confirmed_at), "settled_at": d(c.settled_at),
        "settle_voucher": c.settle_voucher, "void_reason": c.void_reason,
        "remark": c.remark, "created_at": d(c.created_at),
    }


# ============================ 介绍关系 ============================
@router.get("", response_model=dict)
async def list_referrals(customer_id: Optional[int] = Query(None), referrer_type: Optional[str] = Query(None),
                         referrer_id: Optional[int] = Query(None), db: Session = Depends(get_db),
                         uid: int = Depends(get_uid)):
    q = db.query(Referral).filter(Referral.is_deleted == 0)
    if customer_id:
        q = q.filter(Referral.customer_id == customer_id)
    if referrer_type:
        q = q.filter(Referral.referrer_type == referrer_type)
    if referrer_id:
        q = q.filter(Referral.referrer_id == referrer_id)
    rows = q.order_by(Referral.id.desc()).all()
    items = []
    for r in rows:
        cust = db.query(Customer).filter(Customer.id == r.customer_id).first()
        items.append({
            "id": r.id, "customer_id": r.customer_id, "customer_name": cust.name if cust else '',
            "referrer_type": r.referrer_type, "referrer_id": r.referrer_id,
            "referrer_name": _referrer_name(db, r.referrer_type, r.referrer_id),
            "share_ratio": num(r.share_ratio), "is_primary": r.is_primary,
            "refer_start_at": d(r.refer_start_at), "valid_until": d(r.valid_until),
            "status": r.status, "remark": r.remark, "created_at": d(r.created_at),
            "created_by_name": _uname(db, r.created_by),
        })
    return ok(items)


@router.post("", response_model=dict)
async def create_referral(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    cid = data.get('customer_id')
    rtype = data.get('referrer_type') or 'partner'
    rid = data.get('referrer_id')
    if not cid or not rid:
        raise HTTPException(400, "客户和介绍人不能为空")
    if rtype not in ('partner', 'customer', 'contact'):
        raise HTTPException(400, "介绍人类型无效")
    customer = db.query(Customer).filter(Customer.id == cid, Customer.is_deleted == 0).first()
    if not customer:
        raise HTTPException(404, "客户不存在")
    if rtype == 'customer' and int(rid) == int(cid):
        raise HTTPException(400, "客户不能介绍自己")
    if rtype == 'partner' and not db.query(Partner).filter(Partner.id == rid, Partner.is_deleted == 0).first():
        raise HTTPException(404, "介绍人（合作方）不存在")
    if rtype == 'customer' and not db.query(Customer).filter(Customer.id == rid, Customer.is_deleted == 0).first():
        raise HTTPException(404, "介绍人（客户）不存在")
    share = Decimal(str(data.get('share_ratio') if data.get('share_ratio') is not None else 100))
    if share <= 0 or share > 100:
        raise HTTPException(400, "分成比例必须在 0~100 之间")
    exist_active = db.query(Referral).filter(Referral.customer_id == cid, Referral.is_deleted == 0,
                                             Referral.status == 1).all()
    if any(r.referrer_type == rtype and r.referrer_id == int(rid) for r in exist_active):
        raise HTTPException(409, "该介绍人已登记在此客户名下")
    used = sum(Decimal(str(r.share_ratio or 0)) for r in exist_active)
    if used + share > 100:
        raise HTTPException(400, f"该客户介绍人分成比例合计不能超过 100%，已占用 {used}%")
    rf = Referral(
        customer_id=cid, referrer_type=rtype, referrer_id=int(rid), share_ratio=share,
        is_primary=1 if not exist_active else 0,
        refer_start_at=datetime.now(), valid_until=parse_date(data.get('valid_until')),
        status=1, remark=data.get('remark'), created_by=me.id,
    )
    db.add(rf)
    db.flush()
    apply_points(db, rtype, int(rid), 'lead_registered', biz_type='referral', biz_id=rf.id,
                 customer_id=cid, referral_id=rf.id, remark=f"登记介绍关系：{customer.name}", user_id=me.id)
    referrer_name = _referrer_name(db, rtype, int(rid))
    log_change(
        db, me.id, 'referrals', 'CREATE',
        f"登记介绍关系：客户 {customer.name}（ID {cid}），介绍人 {referrer_name}（{rtype}#{rid}），分成比例 {num(share)}%",
        before=None,
        after={'customer_id': cid, 'referrer_type': rtype, 'referrer_id': int(rid), 'share_ratio': num(share)},
        labels={'customer_id': '客户ID', 'referrer_type': '介绍人类型', 'referrer_id': '介绍人ID', 'share_ratio': '分成比例'},
    )
    db.commit()
    db.refresh(rf)
    return ok({"id": rf.id, "share_ratio": num(rf.share_ratio)}, "介绍关系已登记")


@router.put("/{referral_id}", response_model=dict)
async def update_referral(referral_id: int, data: dict = Body(...), db: Session = Depends(get_db),
                          me: User = Depends(get_me)):
    rf = db.query(Referral).filter(Referral.id == referral_id, Referral.is_deleted == 0).first()
    if not rf:
        raise HTTPException(404, "介绍关系不存在")
    if 'share_ratio' in data:
        share = Decimal(str(data['share_ratio']))
        if share <= 0 or share > 100:
            raise HTTPException(400, "分成比例必须在 0~100 之间")
        others = db.query(Referral).filter(Referral.customer_id == rf.customer_id, Referral.is_deleted == 0,
                                           Referral.status == 1, Referral.id != rf.id).all()
        if sum(Decimal(str(o.share_ratio or 0)) for o in others) + share > 100:
            raise HTTPException(400, "该客户介绍人分成比例合计不能超过 100%")
        rf.share_ratio = share
    for k in ('valid_until', 'status', 'remark'):
        if k in data:
            setattr(rf, k, parse_date(data[k]) if k == 'valid_until' else data[k])
    db.commit()
    return ok({"id": rf.id}, "更新成功")


@router.delete("/{referral_id}", response_model=dict)
async def delete_referral(referral_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    rf = db.query(Referral).filter(Referral.id == referral_id, Referral.is_deleted == 0).first()
    if not rf:
        raise HTTPException(404, "介绍关系不存在")
    rf.is_deleted = 1
    log_change(
        db, me.id, 'referrals', 'DELETE',
        f"删除介绍关系 #{rf.id}：客户ID {rf.customer_id}，介绍人 {_referrer_name(db, rf.referrer_type, rf.referrer_id)}",
        before={'is_deleted': 0, 'share_ratio': num(rf.share_ratio)},
        after={'is_deleted': 1, 'share_ratio': num(rf.share_ratio)},
        labels={'is_deleted': '是否删除', 'share_ratio': '分成比例'},
    )
    db.commit()
    return ok(None, "删除成功")


# ============================ 积分等级 ============================
@router.get("/levels", response_model=dict)
async def list_levels(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(ReferralLevel).order_by(ReferralLevel.sort_order, ReferralLevel.id).all()
    return ok([{"id": r.id, "level_code": r.level_code, "name": r.name, "min_points": num(r.min_points),
                "sort_order": r.sort_order, "status": r.status, "remark": r.remark} for r in rows])


@router.post("/levels", response_model=dict)
async def create_level(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if not data.get('level_code') or not data.get('name'):
        raise HTTPException(400, "等级编码和名称不能为空")
    if db.query(ReferralLevel).filter(ReferralLevel.level_code == data['level_code']).first():
        raise HTTPException(400, "等级编码已存在")
    r = ReferralLevel(level_code=data['level_code'], name=data['name'],
                      min_points=Decimal(str(data.get('min_points') or 0)),
                      sort_order=data.get('sort_order', 0), status=data.get('status', 1),
                      remark=data.get('remark'))
    db.add(r)
    db.commit()
    db.refresh(r)
    return ok({"id": r.id}, "已创建")


@router.put("/levels/{level_id}", response_model=dict)
async def update_level(level_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(ReferralLevel).filter(ReferralLevel.id == level_id).first()
    if not r:
        raise HTTPException(404, "等级不存在")
    for k in ('name', 'sort_order', 'status', 'remark'):
        if k in data:
            setattr(r, k, data[k])
    if 'min_points' in data:
        r.min_points = Decimal(str(data['min_points'] or 0))
    db.commit()
    return ok({"id": r.id}, "更新成功")


@router.delete("/levels/{level_id}", response_model=dict)
async def delete_level(level_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(ReferralLevel).filter(ReferralLevel.id == level_id).first()
    if not r:
        raise HTTPException(404, "等级不存在")
    db.delete(r)
    db.commit()
    return ok(None, "删除成功")


# ============================ 积分规则 ============================
@router.get("/point-rules", response_model=dict)
async def list_point_rules(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(PointRule).order_by(PointRule.id).all()
    return ok([{"id": r.id, "point_type": r.point_type, "name": r.name, "points": num(r.points),
                "per_amount": num(r.per_amount), "condition_json": r.condition_json,
                "status": r.status, "remark": r.remark} for r in rows])


@router.post("/point-rules", response_model=dict)
async def create_point_rule(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if not data.get('point_type') or not data.get('name'):
        raise HTTPException(400, "动作类型和名称不能为空")
    r = PointRule(point_type=data['point_type'], name=data['name'],
                  points=Decimal(str(data.get('points') or 0)),
                  per_amount=Decimal(str(data['per_amount'])) if data.get('per_amount') else None,
                  condition_json=data.get('condition_json'), status=data.get('status', 1),
                  remark=data.get('remark'))
    db.add(r)
    db.commit()
    db.refresh(r)
    return ok({"id": r.id}, "已创建")


@router.put("/point-rules/{rule_id}", response_model=dict)
async def update_point_rule(rule_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(PointRule).filter(PointRule.id == rule_id).first()
    if not r:
        raise HTTPException(404, "积分规则不存在")
    for k in ('name', 'status', 'remark'):
        if k in data:
            setattr(r, k, data[k])
    if 'points' in data:
        r.points = Decimal(str(data['points'] or 0))
    if 'per_amount' in data:
        r.per_amount = Decimal(str(data['per_amount'])) if data['per_amount'] else None
    db.commit()
    return ok({"id": r.id}, "更新成功")


@router.delete("/point-rules/{rule_id}", response_model=dict)
async def delete_point_rule(rule_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(PointRule).filter(PointRule.id == rule_id).first()
    if not r:
        raise HTTPException(404, "积分规则不存在")
    db.delete(r)
    db.commit()
    return ok(None, "删除成功")


# ============================ 积分流水 ============================
@router.get("/points", response_model=dict)
async def list_points(referrer_type: Optional[str] = Query(None), referrer_id: Optional[int] = Query(None),
                      limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db),
                      uid: int = Depends(get_uid)):
    q = db.query(PointLog)
    if referrer_type:
        q = q.filter(PointLog.referrer_type == referrer_type)
    if referrer_id:
        q = q.filter(PointLog.referrer_id == referrer_id)
    rows = q.order_by(PointLog.id.desc()).limit(limit).all()
    return ok([{
        "id": r.id, "referrer_type": r.referrer_type, "referrer_id": r.referrer_id,
        "referrer_name": _referrer_name(db, r.referrer_type, r.referrer_id),
        "customer_id": r.customer_id, "point_type": r.point_type, "points": num(r.points),
        "biz_type": r.biz_type, "biz_id": r.biz_id, "remark": r.remark, "created_at": d(r.created_at),
    } for r in rows])


@router.get("/points/summary", response_model=dict)
async def points_summary(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(PointLog.referrer_type, PointLog.referrer_id, func.sum(PointLog.points)) \
        .group_by(PointLog.referrer_type, PointLog.referrer_id).all()
    levels = db.query(ReferralLevel).filter(ReferralLevel.status == 1) \
        .order_by(ReferralLevel.min_points.desc()).all()
    items = []
    for rtype, rid, total in rows:
        total = Decimal(str(total or 0))
        lv = next((l for l in levels if total >= Decimal(str(l.min_points or 0))), None)
        items.append({"referrer_type": rtype, "referrer_id": rid,
                      "referrer_name": _referrer_name(db, rtype, rid), "points": float(total),
                      "level_code": lv.level_code if lv else None, "level_name": lv.name if lv else None})
    items.sort(key=lambda x: -x['points'])
    return ok(items)


@router.post("/points/adjust", response_model=dict)
async def adjust_points(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    rtype = data.get('referrer_type') or 'partner'
    rid = data.get('referrer_id')
    try:
        pts = Decimal(str(data.get('points')))
    except Exception:
        raise HTTPException(400, "积分值无效")
    if not rid or pts == 0:
        raise HTTPException(400, "介绍人和积分不能为空")
    before_total = referrer_points_total(db, rtype, int(rid))
    log = PointLog(referrer_type=rtype, referrer_id=int(rid), customer_id=data.get('customer_id'),
                   point_type='manual', points=pts, remark=data.get('remark') or '手工调整', created_by=me.id)
    db.add(log)
    db.flush()
    after_total = referrer_points_total(db, rtype, int(rid))
    log_change(
        db, me.id, 'referrals', 'UPDATE',
        f"手工调整积分：介绍人 {_referrer_name(db, rtype, int(rid))}（{rtype}#{rid}），"
        f"调整 {pts} 分，原因：{log.remark}",
        before={'points_total': float(before_total), 'adjust': None},
        after={'points_total': float(after_total), 'adjust': float(pts)},
        labels={'points_total': '积分总额', 'adjust': '本次调整分值'},
    )
    db.commit()
    db.refresh(log)
    lv, total = current_level(db, rtype, int(rid))
    return ok({"id": log.id, "total": float(total), "level_name": lv.name if lv else None}, "积分已调整")


# ============================ 提成规则 ============================
@router.get("/commission-rules", response_model=dict)
async def list_commission_rules(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(CommissionRule).filter(CommissionRule.is_deleted == 0) \
        .order_by(CommissionRule.priority.desc(), CommissionRule.id.desc()).all()
    items = []
    for r in rows:
        items.append({
            "id": r.id, "name": r.name, "referrer_type": r.referrer_type, "referrer_id": r.referrer_id,
            "referrer_name": _referrer_name(db, r.referrer_type, r.referrer_id) if r.referrer_id else None,
            "level_code": r.level_code, "channel_id": r.channel_id, "business_line_id": r.business_line_id,
            "legal_entity_id": r.legal_entity_id, "ratio": num(r.ratio),
            "effective_from": d(r.effective_from), "effective_to": d(r.effective_to),
            "priority": r.priority, "status": r.status, "remark": r.remark,
        })
    return ok(items)


@router.post("/commission-rules", response_model=dict)
async def create_commission_rule(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if not data.get('name'):
        raise HTTPException(400, "规则名称不能为空")
    try:
        ratio = Decimal(str(data.get('ratio')))
    except Exception:
        raise HTTPException(400, "提成比例无效")
    if ratio < 0 or ratio > 100:
        raise HTTPException(400, "提成比例必须在 0~100 之间")
    r = CommissionRule(
        name=data['name'], referrer_type=data.get('referrer_type') or None,
        referrer_id=data.get('referrer_id') or None, level_code=data.get('level_code') or None,
        channel_id=data.get('channel_id') or None, business_line_id=data.get('business_line_id') or None,
        legal_entity_id=data.get('legal_entity_id') or None, ratio=ratio,
        effective_from=parse_date(data.get('effective_from')), effective_to=parse_date(data.get('effective_to')),
        priority=data.get('priority', 0), status=data.get('status', 1), remark=data.get('remark'),
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return ok({"id": r.id}, "提成规则已创建")


@router.put("/commission-rules/{rule_id}", response_model=dict)
async def update_commission_rule(rule_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(CommissionRule).filter(CommissionRule.id == rule_id, CommissionRule.is_deleted == 0).first()
    if not r:
        raise HTTPException(404, "提成规则不存在")
    for k in ('name', 'referrer_type', 'referrer_id', 'level_code', 'channel_id', 'business_line_id',
              'legal_entity_id', 'priority', 'status', 'remark'):
        if k in data:
            setattr(r, k, data[k] or None if k.endswith('_id') or k in ('referrer_type', 'level_code') else data[k])
    if 'ratio' in data:
        ratio = Decimal(str(data['ratio']))
        if ratio < 0 or ratio > 100:
            raise HTTPException(400, "提成比例必须在 0~100 之间")
        r.ratio = ratio
    for k in ('effective_from', 'effective_to'):
        if k in data:
            setattr(r, k, parse_date(data[k]))
    db.commit()
    return ok({"id": r.id}, "更新成功")


@router.delete("/commission-rules/{rule_id}", response_model=dict)
async def delete_commission_rule(rule_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(CommissionRule).filter(CommissionRule.id == rule_id, CommissionRule.is_deleted == 0).first()
    if not r:
        raise HTTPException(404, "提成规则不存在")
    r.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


# ============================ 提成流水（三步结算：待确认→已确认→已结算） ============================
@router.get("/commissions", response_model=dict)
async def list_commissions(status: Optional[str] = Query(None), referrer_type: Optional[str] = Query(None),
                           referrer_id: Optional[int] = Query(None), customer_id: Optional[int] = Query(None),
                           limit: int = Query(300, ge=1, le=1000), db: Session = Depends(get_db),
                           uid: int = Depends(get_uid)):
    q = db.query(CommissionLog)
    if status:
        q = q.filter(CommissionLog.status == status)
    if referrer_type:
        q = q.filter(CommissionLog.referrer_type == referrer_type)
    if referrer_id:
        q = q.filter(CommissionLog.referrer_id == referrer_id)
    if customer_id:
        q = q.filter(CommissionLog.customer_id == customer_id)
    rows = q.order_by(CommissionLog.id.desc()).limit(limit).all()
    summary_rows = db.query(CommissionLog.status, func.sum(CommissionLog.amount)).group_by(CommissionLog.status).all()
    summary = {s: float(a or 0) for s, a in summary_rows}
    return ok({"items": [_commission_dict(db, c) for c in rows], "summary": summary})


@router.post("/commissions/{cid}/confirm", response_model=dict)
async def confirm_commission(cid: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    c = db.query(CommissionLog).filter(CommissionLog.id == cid).first()
    if not c:
        raise HTTPException(404, "提成流水不存在")
    if c.status != 'pending':
        raise HTTPException(400, "只有待确认流水可确认")
    c.status = 'confirmed'
    c.confirmed_by = me.id
    c.confirmed_at = datetime.now()
    db.commit()
    return ok({"id": c.id}, "已确认")


@router.post("/commissions/{cid}/settle", response_model=dict)
async def settle_commission(cid: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                            me: User = Depends(get_me)):
    """结算提成流水：置为已结算，并在同事务为正金额提成生成待审批付款单（Payout）。

    付款单说明：
    - 单号按 next_no(db, 'payout') 生成；amount 为提成金额；partner_id 留空（不混用合作方外键）；
    - extra_json 记录 {"commission_id": c.id} 便于追溯；初始 status='pending'，同时生成审批单，
      在财务管理付款列表与审批中心均可见，审批通过后自动转为 approved 再标记付款；
    - 负数冲回流水（amount<=0）仅标记已结算，不生成负金额付款单。

    Args:
        cid: 提成流水 ID。
        data: 请求体，可带 settle_voucher（结算凭证号）。
        db: 数据库会话。
        me: 当前操作人。

    Returns:
        dict: 统一响应，data 含提成 id、payout_id、payout_no。
    """
    c = db.query(CommissionLog).filter(CommissionLog.id == cid).first()
    if not c:
        raise HTTPException(404, "提成流水不存在")
    if c.status != 'confirmed':
        raise HTTPException(400, "只有已确认流水可结算（先确认再结算）")
    before_snap = {'status': c.status, 'amount': c.amount, 'settle_voucher': c.settle_voucher}
    c.status = 'settled'
    c.settled_at = datetime.now()
    c.settle_voucher = data.get('settle_voucher') or data.get('voucher')

    referrer_name = _referrer_name(db, c.referrer_type, c.referrer_id)
    amount = Decimal(str(c.amount or 0))
    payout_id = None
    payout_no = None
    if amount > 0:
        reason_text = f"介绍人提成结算（提成ID #{c.id}，介绍人：{referrer_name}）"
        payout = Payout(
            payout_no=next_no(db, 'payout'),
            amount=amount,
            payout_date=date.today(),
            voucher_no=c.settle_voucher or None,
            reason=reason_text,
            status='pending',
            remark=reason_text,
            extra_json={"commission_id": c.id},
            created_by=me.id,
        )
        db.add(payout)
        db.flush()
        # 进入统一审批流：即使当前未配置审批规则也需人工审批（不自动通过），保证付款审批可见可控
        ap = create_approval(
            db, 'payout', 'payout', payout.id,
            f"介绍人提成付款 {payout.payout_no} ¥{amount}",
            amount=amount,
            content_json={"payout_no": payout.payout_no, "commission_id": c.id, "reason": payout.reason},
            applicant=me, auto_approve_if_no_rule=False,
        )
        payout.status = 'approved' if ap.status == 'approved' else 'pending'
        payout_id = payout.id
        payout_no = payout.payout_no

    after_snap = {'status': c.status, 'amount': c.amount, 'settle_voucher': c.settle_voucher}
    log_change(
        db, me.id, 'referrals', 'UPDATE',
        f"介绍人提成结算：提成ID #{c.id}，介绍人 {referrer_name}，金额 ¥{amount}，"
        f"生成付款单 {payout_no or '无（非正金额冲回）'}",
        before=before_snap, after=after_snap,
        labels={'status': '状态', 'amount': '提成金额', 'settle_voucher': '结算凭证号'},
    )
    db.commit()
    return ok({"id": c.id, "payout_id": payout_id, "payout_no": payout_no}, "已结算")


@router.post("/commissions/{cid}/void", response_model=dict)
async def void_commission(cid: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                          me: User = Depends(get_me)):
    c = db.query(CommissionLog).filter(CommissionLog.id == cid).first()
    if not c:
        raise HTTPException(404, "提成流水不存在")
    if c.status == 'settled':
        raise HTTPException(400, "已结算流水不可作废")
    c.status = 'void'
    c.void_reason = data.get('reason') or '手工作废'
    db.commit()
    return ok({"id": c.id}, "已作废")


# ============================ 介绍人门户 ============================
@router.get("/portal/my", response_model=dict)
async def referral_portal(partner_id: Optional[int] = Query(None), db: Session = Depends(get_db),
                          me: User = Depends(get_me)):
    """介绍人查看：我介绍客户的成交信息（合同/实收）、我的提成与积分。
    介绍人账号（user_type=referrer 且绑定 partner_id）只看自己；管理员可传 partner_id 查看。"""
    pid = me.partner_id
    if me.is_superuser or me.user_type == 'staff':
        if partner_id:
            pid = partner_id
    if not pid:
        raise HTTPException(400, "当前账号未绑定介绍人（合作方）")
    referrer_type, referrer_id = 'partner', pid
    partner = db.query(Partner).filter(Partner.id == pid).first()
    lv, total_points = current_level(db, referrer_type, referrer_id)

    refs = db.query(Referral).filter(Referral.referrer_type == referrer_type,
                                     Referral.referrer_id == referrer_id,
                                     Referral.is_deleted == 0).order_by(Referral.id.desc()).all()
    customers = []
    total_contract = Decimal('0')
    total_received = Decimal('0')
    for rf in refs:
        cust = db.query(Customer).filter(Customer.id == rf.customer_id).first()
        if not cust:
            continue
        contracts = db.query(Contract).filter(Contract.customer_id == cust.id, Contract.is_deleted == 0,
                                              Contract.direction == 'sale').all()
        c_amount = sum(Decimal(str(c.amount or 0)) for c in contracts)
        payments = db.query(Payment).filter(Payment.customer_id == cust.id, Payment.is_deleted == 0).all()
        received = sum(Decimal(str(p.amount or 0)) for p in payments)
        logs = db.query(CommissionLog).filter(CommissionLog.referral_id == rf.id).all()
        my_comm = sum(Decimal(str(l.amount or 0)) for l in logs if l.status != 'void')
        settled = sum(Decimal(str(l.amount or 0)) for l in logs if l.status == 'settled')
        total_contract += c_amount
        total_received += received
        customers.append({
            "referral_id": rf.id, "customer_id": cust.id, "customer_name": cust.name,
            "referral_status": rf.status, "share_ratio": num(rf.share_ratio),
            "refer_start_at": d(rf.refer_start_at), "valid_until": d(rf.valid_until),
            "first_deal_at": d(cust.first_deal_at),
            "deal_status": "已成交" if (contracts or received > 0) else "跟进中",
            "contract_count": len(contracts), "contract_amount": float(c_amount),
            "received_amount": float(received),
            "commission_total": float(my_comm), "commission_settled": float(settled),
            "contracts": [{"id": c.id, "contract_no": c.contract_no, "name": c.name,
                           "amount": num(c.amount), "sign_date": d(c.sign_date), "status": c.status}
                          for c in contracts],
        })
    comm_logs = db.query(CommissionLog).filter(
        CommissionLog.referrer_type == referrer_type, CommissionLog.referrer_id == referrer_id
    ).order_by(CommissionLog.id.desc()).limit(200).all()
    point_logs = db.query(PointLog).filter(
        PointLog.referrer_type == referrer_type, PointLog.referrer_id == referrer_id
    ).order_by(PointLog.id.desc()).limit(100).all()
    pending_comm = sum(Decimal(str(c.amount or 0)) for c in comm_logs if c.status == 'pending')
    confirmed_comm = sum(Decimal(str(c.amount or 0)) for c in comm_logs if c.status == 'confirmed')
    settled_comm = sum(Decimal(str(c.amount or 0)) for c in comm_logs if c.status == 'settled')
    return ok({
        "partner": {"id": partner.id, "name": partner.name, "partner_no": partner.partner_no,
                    "phone": partner.phone} if partner else None,
        "level": {"level_code": lv.level_code, "name": lv.name, "min_points": num(lv.min_points)} if lv else None,
        "points": float(total_points),
        "summary": {"contract_amount": float(total_contract), "received_amount": float(total_received),
                    "commission_pending": float(pending_comm), "commission_confirmed": float(confirmed_comm),
                    "commission_settled": float(settled_comm),
                    "commission_total": float(pending_comm + confirmed_comm + settled_comm)},
        "customers": customers,
        "commissions": [_commission_dict(db, c) for c in comm_logs],
        "points_logs": [{"id": p.id, "point_type": p.point_type, "points": num(p.points),
                         "remark": p.remark, "created_at": d(p.created_at)} for p in point_logs],
    })
