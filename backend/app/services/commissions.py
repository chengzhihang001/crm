"""
介绍人积分与提成计算（主表定稿：提成按实收计算、比例优先级、负数冲回、积分规则可配）
优先级：介绍人单独约定 > 积分等级 > 渠道/业务线/主体默认；同优先级按 priority 大者优先、再按 id 大者。
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy.orm import Session

from app.models.referral import (
    Referral, ReferralLevel, PointRule, PointLog, CommissionRule, CommissionLog,
)
from app.models.payment import Payment


def _q2(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def referrer_points_total(db: Session, referrer_type: str, referrer_id: int) -> Decimal:
    rows = db.query(PointLog.points).filter(
        PointLog.referrer_type == referrer_type, PointLog.referrer_id == referrer_id
    ).all()
    return sum((Decimal(str(r[0] or 0)) for r in rows), Decimal('0'))


def current_level(db: Session, referrer_type: str, referrer_id: int):
    total = referrer_points_total(db, referrer_type, referrer_id)
    levels = db.query(ReferralLevel).filter(ReferralLevel.status == 1) \
        .order_by(ReferralLevel.min_points.desc()).all()
    for lv in levels:
        if total >= Decimal(str(lv.min_points or 0)):
            return lv, total
    return (levels[-1] if levels else None), total


def resolve_commission_rule(db: Session, referral: Referral, pay_date: date):
    level, _ = current_level(db, referral.referrer_type, referral.referrer_id)
    level_code = level.level_code if level else None
    rules = db.query(CommissionRule).filter(
        CommissionRule.is_deleted == 0, CommissionRule.status == 1
    ).all()
    best = None
    best_key = None
    for r in rules:
        if r.effective_from and pay_date and pay_date < r.effective_from:
            continue
        if r.effective_to and pay_date and pay_date > r.effective_to:
            continue
        if r.referrer_type and r.referrer_type != referral.referrer_type:
            continue
        if r.referrer_id and r.referrer_id != referral.referrer_id:
            continue
        if r.level_code and r.level_code != level_code:
            continue
        # 渠道/业务线/主体 匹配由调用方补充（默认规则空=不限；这里仅做不冲突过滤）
        specificity = sum(1 for x in (r.referrer_id, r.referrer_type, r.level_code, r.channel_id,
                                       r.business_line_id, r.legal_entity_id) if x)
        key = (r.priority or 0, specificity, r.id)
        if best_key is None or key > best_key:
            best_key, best = key, r
    return best


def apply_points(db: Session, referrer_type: str, referrer_id: int, point_type: str,
                 biz_type: str = None, biz_id: int = None, customer_id: int = None,
                 referral_id: int = None, base_amount=None, remark: str = None, user_id=None):
    """按积分规则写积分流水；base_amount 用于按金额阶梯的规则（每满 per_amount 得 points 分）"""
    rules = db.query(PointRule).filter(PointRule.point_type == point_type, PointRule.status == 1).all()
    out = []
    for r in rules:
        pts = Decimal(str(r.points or 0))
        if r.per_amount and Decimal(str(r.per_amount)) > 0 and base_amount is not None:
            times = int(Decimal(str(abs(base_amount))) // Decimal(str(r.per_amount)))
            if point_type.endswith('reverse') or (base_amount is not None and float(base_amount) < 0):
                pts = -pts * times
            else:
                pts = pts * times
        elif base_amount is not None and float(base_amount) < 0:
            pts = -pts * max(1, int(abs(float(base_amount)) // 10000)) if r.per_amount else -pts
        if pts == 0 and not r.per_amount:
            continue
        log = PointLog(referrer_type=referrer_type, referrer_id=referrer_id, referral_id=referral_id,
                       customer_id=customer_id, point_type=point_type, points=pts,
                       biz_type=biz_type, biz_id=biz_id, remark=remark or r.name, created_by=user_id)
        db.add(log)
        out.append(log)
    return out


def apply_commission_for_payment(db: Session, payment: Payment):
    """收款到账 → 按介绍关系生成提成流水；退款负数单 → 生成冲回流水。调用方负责 commit。"""
    pay_date = payment.payment_date.date() if hasattr(payment.payment_date, 'date') else payment.payment_date
    if payment.payment_kind != 'refund' and (payment.amount or 0) > 0:
        referrals = db.query(Referral).filter(
            Referral.customer_id == payment.customer_id, Referral.is_deleted == 0, Referral.status == 1
        ).all()
        for rf in referrals:
            if rf.valid_until and pay_date and pay_date > rf.valid_until:
                continue
            rule = resolve_commission_rule(db, rf, pay_date)
            if not rule:
                continue
            eff_ratio = _q2(Decimal(str(rule.ratio or 0)) * Decimal(str(rf.share_ratio or 100)) / Decimal('100'))
            base = Decimal(str(payment.amount or 0))
            amt = _q2(base * eff_ratio / Decimal('100'))
            db.add(CommissionLog(
                referrer_type=rf.referrer_type, referrer_id=rf.referrer_id, referral_id=rf.id,
                customer_id=payment.customer_id, contract_id=payment.contract_id, payment_id=payment.id,
                base_amount=base, ratio=eff_ratio, amount=amt, log_kind='earn', status='pending',
                remark=f"收款 {payment.payment_no} 按实收计提（规则：{rule.name}）",
            ))
            apply_points(db, rf.referrer_type, rf.referrer_id, 'received_per_10000',
                         biz_type='payment', biz_id=payment.id, customer_id=payment.customer_id,
                         referral_id=rf.id, base_amount=base, remark=f"回款 {payment.payment_no}")
    elif payment.payment_kind == 'refund':
        earns = db.query(CommissionLog).filter(
            CommissionLog.payment_id == payment.original_payment_id,
            CommissionLog.log_kind == 'earn', CommissionLog.status != 'void'
        ).all()
        base = Decimal(str(payment.amount or 0))  # 负数
        for e in earns:
            amt = _q2(base * Decimal(str(e.ratio or 0)) / Decimal('100'))
            if amt == 0:
                continue
            db.add(CommissionLog(
                referrer_type=e.referrer_type, referrer_id=e.referrer_id, referral_id=e.referral_id,
                customer_id=e.customer_id, contract_id=e.contract_id, payment_id=payment.id,
                base_amount=base, ratio=e.ratio, amount=amt, log_kind='reversal', status='pending',
                remark=f"退款 {payment.payment_no} 冲回（原计提流水 #{e.id}）",
            ))
            apply_points(db, e.referrer_type, e.referrer_id, 'received_per_10000',
                         biz_type='payment', biz_id=payment.id, customer_id=e.customer_id,
                         referral_id=e.referral_id, base_amount=base, remark=f"退款冲回 {payment.payment_no}")
    db.flush()
