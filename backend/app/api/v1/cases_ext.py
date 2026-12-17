"""
案件扩展路由：案件当事人（可多方） / 案件跟进标无效
以及客户跟进标无效（主管防止刷记录：标无效后不计入跟踪、不重置划转倒计时）
"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, d, get_me, get_uid, notify, ensure_in_scope, check_scope_by_uid
from app.models.case import Case, CaseNote
from app.models.delivery import CaseParty
from app.models.follow_record import FollowRecord
from app.models.user import User

cases_router = APIRouter()       # -> /cases
follow_router = APIRouter()      # -> /follow-records


def _party_dict(p: CaseParty):
    return {
        "id": p.id, "case_id": p.case_id, "party_type": p.party_type, "name": p.name,
        "id_type": p.id_type, "id_no": p.id_no, "phone": p.phone, "address": p.address,
        "debt_amount": float(p.debt_amount) if p.debt_amount is not None else None,
        "is_primary": p.is_primary, "remark": p.remark,
    }


def _can_invalidate(me: User):
    if me.is_superuser:
        return True
    roles = [r for r in (me.roles or []) if r.status == 1 and not r.is_deleted]
    return any((r.data_scope or '') == 'all' for r in roles)


@cases_router.get("/{case_id}/parties", response_model=dict)
async def list_parties(case_id: int, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    case = db.query(Case).filter(Case.id == case_id, Case.is_deleted == 0).first()
    if not case:
        raise HTTPException(404, "案件不存在")
    check_scope_by_uid(db, uid, 'case', case, '案件')
    rows = db.query(CaseParty).filter(CaseParty.case_id == case_id, CaseParty.is_deleted == 0) \
        .order_by(CaseParty.is_primary.desc(), CaseParty.id).all()
    return ok([_party_dict(p) for p in rows])


@cases_router.post("/{case_id}/parties", response_model=dict)
async def create_party(case_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    case = db.query(Case).filter(Case.id == case_id, Case.is_deleted == 0).first()
    if not case:
        raise HTTPException(404, "案件不存在")
    ensure_in_scope(db, me, 'case', case, '案件')
    if not data.get('name'):
        raise HTTPException(400, "当事人姓名/名称不能为空")
    p = CaseParty(
        case_id=case_id, party_type=data.get('party_type') or 'debtor', name=data['name'],
        id_type=data.get('id_type'), id_no=data.get('id_no'), phone=data.get('phone'),
        address=data.get('address'), debt_amount=data.get('debt_amount'),
        is_primary=1 if data.get('is_primary') else 0, remark=data.get('remark'),
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return ok(_party_dict(p), "已添加当事人")


@cases_router.put("/parties/{party_id}", response_model=dict)
async def update_party(party_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    p = db.query(CaseParty).filter(CaseParty.id == party_id, CaseParty.is_deleted == 0).first()
    if not p:
        raise HTTPException(404, "当事人不存在")
    ensure_in_scope(db, me, 'case', db.query(Case).filter(Case.id == p.case_id).first(), '案件')
    for k in ('party_type', 'name', 'id_type', 'id_no', 'phone', 'address', 'debt_amount', 'is_primary', 'remark'):
        if k in data:
            setattr(p, k, data[k])
    db.commit()
    return ok(_party_dict(p), "更新成功")


@cases_router.delete("/parties/{party_id}", response_model=dict)
async def delete_party(party_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    p = db.query(CaseParty).filter(CaseParty.id == party_id, CaseParty.is_deleted == 0).first()
    if not p:
        raise HTTPException(404, "当事人不存在")
    ensure_in_scope(db, me, 'case', db.query(Case).filter(Case.id == p.case_id).first(), '案件')
    p.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


@cases_router.post("/notes/{note_id}/invalidate", response_model=dict)
async def invalidate_case_note(note_id: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                               me: User = Depends(get_me)):
    if not _can_invalidate(me):
        raise HTTPException(403, "只有管理人员可将跟进标为无效")
    n = db.query(CaseNote).filter(CaseNote.id == note_id, CaseNote.is_deleted == 0).first()
    if not n:
        raise HTTPException(404, "案件跟进不存在")
    n.is_valid = 0
    n.invalidated_by = me.id
    n.invalidated_at = datetime.now()
    n.invalid_reason = data.get('reason') or '主管标无效'
    if n.created_by:
        notify(db, n.created_by, 'system', "你的案件跟进被标为无效",
               f"原因：{n.invalid_reason}", 'case_note', n.id)
    db.commit()
    return ok({"id": n.id, "is_valid": n.is_valid}, "已标无效")


@follow_router.post("/{record_id}/invalidate", response_model=dict)
async def invalidate_follow(record_id: int, data: dict = Body(default={}), db: Session = Depends(get_db),
                            me: User = Depends(get_me)):
    if not _can_invalidate(me):
        raise HTTPException(403, "只有管理人员可将跟进标为无效")
    fr = db.query(FollowRecord).filter(FollowRecord.id == record_id, FollowRecord.is_deleted == 0).first()
    if not fr:
        raise HTTPException(404, "跟进记录不存在")
    fr.is_valid = 0
    fr.invalidated_by = me.id
    fr.invalidated_at = datetime.now()
    fr.invalid_reason = data.get('reason') or '主管标无效'
    if fr.created_by:
        notify(db, fr.created_by, 'system', "你的客户跟进被标为无效",
               f"原因：{fr.invalid_reason}", 'follow_record', fr.id)
    db.commit()
    return ok({"id": fr.id, "is_valid": fr.is_valid}, "已标无效")
