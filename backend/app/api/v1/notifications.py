"""
站内通知 / 统一提醒（待办）/ 评论与反馈要求（管理人员评论跟进记录，被要求人须回应）
"""
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, d, parse_dt, get_me, get_uid, notify, add_reminder, resolve_scoped_target
from app.models.customer_ext import Notification, Reminder, RecordComment
from app.models.user import User
from app.models.follow_record import FollowRecord
from app.models.case import CaseNote
from app.models.customer import Customer

notif_router = APIRouter()    # -> /notifications
reminder_router = APIRouter()  # -> /reminders
comment_router = APIRouter()   # -> /comments


def _uname(db, uid):
    if not uid:
        return ''
    u = db.query(User).filter(User.id == uid).first()
    return (u.real_name or u.username) if u else ''


# ============================ 站内通知 ============================
@notif_router.get("", response_model=dict)
async def list_notifications(unread: Optional[int] = Query(None), page: int = Query(1, ge=1),
                             page_size: int = Query(20, ge=1, le=1000),
                             db: Session = Depends(get_db), me: User = Depends(get_me)):
    q = db.query(Notification).filter(Notification.user_id == me.id)
    if unread == 1:
        q = q.filter(Notification.is_read == 0)
    total = q.count()
    rows = q.order_by(Notification.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    items = [{
        "id": n.id, "notif_type": n.notif_type, "title": n.title, "content": n.content,
        "biz_type": n.biz_type, "biz_id": n.biz_id, "is_read": n.is_read,
        "read_at": d(n.read_at), "wecom_push_status": n.wecom_push_status,
        "created_at": d(n.created_at),
    } for n in rows]
    return ok({"items": items, "total": total, "page": page, "page_size": page_size,
               "total_pages": (total + page_size - 1) // page_size,
               "unread_count": db.query(Notification).filter(
                   Notification.user_id == me.id, Notification.is_read == 0).count()})


@notif_router.get("/unread-count", response_model=dict)
async def unread_count(db: Session = Depends(get_db), me: User = Depends(get_me)):
    cnt = db.query(Notification).filter(Notification.user_id == me.id, Notification.is_read == 0).count()
    return ok({"count": cnt})


@notif_router.post("/{notif_id}/read", response_model=dict)
async def read_one(notif_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    n = db.query(Notification).filter(Notification.id == notif_id, Notification.user_id == me.id).first()
    if not n:
        raise HTTPException(404, "通知不存在")
    n.is_read = 1
    n.read_at = datetime.now()
    db.commit()
    return ok({"id": n.id}, "已读")


@notif_router.post("/read-all", response_model=dict)
async def read_all(db: Session = Depends(get_db), me: User = Depends(get_me)):
    db.query(Notification).filter(Notification.user_id == me.id, Notification.is_read == 0) \
        .update({Notification.is_read: 1, Notification.read_at: datetime.now()})
    db.commit()
    return ok(None, "全部已读")


# ============================ 统一提醒/待办 ============================
@reminder_router.get("", response_model=dict)
async def list_reminders(status: Optional[str] = Query(None), mine: Optional[int] = Query(None),
                         page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=1000),
                         db: Session = Depends(get_db), me: User = Depends(get_me)):
    q = db.query(Reminder).filter(Reminder.is_deleted == 0)
    if status:
        q = q.filter(Reminder.status == status)
    if mine == 1:
        q = q.filter(Reminder.owner_id == me.id)
    total = q.count()
    rows = q.order_by(Reminder.status.asc(), Reminder.remind_at.asc(), Reminder.id.desc()) \
        .offset((page - 1) * page_size).limit(page_size).all()
    now = datetime.now()
    items = [{
        "id": r.id, "reminder_type": r.reminder_type, "title": r.title, "content": r.content,
        "remind_at": d(r.remind_at), "owner_id": r.owner_id, "owner_name": _uname(db, r.owner_id),
        "biz_type": r.biz_type, "biz_id": r.biz_id, "customer_id": r.customer_id,
        "status": r.status, "done_at": d(r.done_at), "done_by_name": _uname(db, r.done_by),
        "is_overdue": bool(r.status == 'pending' and r.remind_at and r.remind_at < now),
        "customer_name": (db.query(Customer).filter(Customer.id == r.customer_id).first().name
                          if r.customer_id else None),
    } for r in rows]
    return ok({"items": items, "total": total, "page": page, "page_size": page_size,
               "total_pages": (total + page_size - 1) // page_size,
               "pending_count": db.query(Reminder).filter(
                   Reminder.is_deleted == 0, Reminder.status == 'pending',
                   Reminder.owner_id == me.id).count()})


@reminder_router.post("", response_model=dict)
async def create_reminder(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if not data.get('title'):
        raise HTTPException(400, "提醒标题不能为空")
    remind_at = parse_dt(data.get('remind_at')) or datetime.now()
    r = add_reminder(db, data.get('owner_id') or me.id, data.get('reminder_type') or 'manual',
                     data['title'], remind_at, data.get('biz_type'), data.get('biz_id'),
                     data.get('customer_id'), data.get('content'))
    db.commit()
    db.refresh(r)
    return ok({"id": r.id}, "提醒已创建")


@reminder_router.post("/{reminder_id}/done", response_model=dict)
async def done_reminder(reminder_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(Reminder).filter(Reminder.id == reminder_id, Reminder.is_deleted == 0).first()
    if not r:
        raise HTTPException(404, "提醒不存在")
    r.status = 'done'
    r.done_at = datetime.now()
    r.done_by = me.id
    db.commit()
    return ok({"id": r.id}, "已完成")


@reminder_router.delete("/{reminder_id}", response_model=dict)
async def delete_reminder(reminder_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    r = db.query(Reminder).filter(Reminder.id == reminder_id, Reminder.is_deleted == 0).first()
    if not r:
        raise HTTPException(404, "提醒不存在")
    r.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")


# ============================ 评论与反馈 ============================
def _comment_dict(db, c: RecordComment):
    return {
        "id": c.id, "target_type": c.target_type, "target_id": c.target_id,
        "commenter_id": c.commenter_id, "commenter_name": _uname(db, c.commenter_id),
        "content": c.content, "requires_feedback": c.requires_feedback,
        "feedback_user_id": c.feedback_user_id, "feedback_user_name": _uname(db, c.feedback_user_id),
        "due_at": d(c.due_at), "feedback_status": c.feedback_status,
        "replied_at": d(c.replied_at), "reply_content": c.reply_content,
        "created_at": d(c.created_at),
    }


def _refresh_overdue(db, comments):
    now = datetime.now()
    changed = False
    for c in comments:
        if c.requires_feedback and c.feedback_status == 'pending' and c.due_at and c.due_at < now:
            c.feedback_status = 'overdue'
            changed = True
            if c.feedback_user_id:
                notify(db, c.feedback_user_id, 'feedback_overdue',
                       "评论反馈已逾期", f"请尽快回应评论：{c.content[:50]}", c.target_type, c.target_id)
    if changed:
        db.flush()


@comment_router.get("", response_model=dict)
async def list_comments(target_type: str = Query(...), target_id: int = Query(...),
                        db: Session = Depends(get_db), me: User = Depends(get_me)):
    resolve_scoped_target(db, me, target_type, target_id)
    rows = db.query(RecordComment).filter(
        RecordComment.target_type == target_type, RecordComment.target_id == target_id,
        RecordComment.is_deleted == 0
    ).order_by(RecordComment.id.asc()).all()
    _refresh_overdue(db, rows)
    db.commit()
    return ok([_comment_dict(db, c) for c in rows])


@comment_router.get("/inbox", response_model=dict)
async def my_feedback_inbox(status: Optional[str] = Query(None), db: Session = Depends(get_db),
                            me: User = Depends(get_me)):
    """我被要求反馈的评论（待回应/已逾期/已回应）"""
    q = db.query(RecordComment).filter(
        RecordComment.is_deleted == 0, RecordComment.requires_feedback == 1,
        RecordComment.feedback_user_id == me.id
    )
    rows = q.order_by(RecordComment.id.desc()).limit(200).all()
    _refresh_overdue(db, rows)
    db.commit()
    if status:
        rows = [c for c in rows if c.feedback_status == status]
    items = []
    for c in rows:
        x = _comment_dict(db, c)
        if c.target_type == 'follow_record':
            fr = db.query(FollowRecord).filter(FollowRecord.id == c.target_id).first()
            x['target_summary'] = (fr.follow_content[:80] if fr else '')
            x['customer_name'] = (db.query(Customer).filter(Customer.id == fr.customer_id).first().name
                                  if fr and fr.customer_id else '')
        elif c.target_type == 'case_note':
            cn = db.query(CaseNote).filter(CaseNote.id == c.target_id).first()
            x['target_summary'] = (cn.content[:80] if cn else '')
            x['customer_name'] = cn.client if cn else ''
        else:
            x['target_summary'] = ''
            x['customer_name'] = ''
        items.append(x)
    return ok(items)


@comment_router.post("", response_model=dict)
async def create_comment(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    target_type = data.get('target_type')
    target_id = data.get('target_id')
    content = (data.get('content') or '').strip()
    if target_type not in ('follow_record', 'case_note') or not target_id:
        raise HTTPException(400, "评论对象无效")
    if not content:
        raise HTTPException(400, "评论内容不能为空")
    target = None
    if target_type == 'follow_record':
        target = db.query(FollowRecord).filter(FollowRecord.id == target_id, FollowRecord.is_deleted == 0).first()
    else:
        target = db.query(CaseNote).filter(CaseNote.id == target_id, CaseNote.is_deleted == 0).first()
    if not target:
        raise HTTPException(404, "被评论的记录不存在")
    resolve_scoped_target(db, me, target_type, target_id)
    requires = 1 if data.get('requires_feedback') else 0
    fb_user = data.get('feedback_user_id')
    if requires and not fb_user:
        raise HTTPException(400, "要求反馈时必须指定反馈人")
    if requires and not db.query(User).filter(User.id == fb_user, User.is_deleted == 0).first():
        raise HTTPException(404, "反馈人不存在")
    c = RecordComment(
        target_type=target_type, target_id=target_id, commenter_id=me.id, content=content,
        requires_feedback=requires, feedback_user_id=fb_user if requires else None,
        due_at=parse_dt(data.get('due_at')) if requires else None,
        feedback_status='pending' if requires else None,
    )
    db.add(c)
    db.flush()
    if requires:
        notify(db, fb_user, 'feedback_request', "收到一条要求反馈的评论",
               f"{me.real_name or me.username} 评论了你的记录并要求反馈：{content[:80]}",
               target_type, target_id)
        if c.due_at:
            add_reminder(db, fb_user, 'feedback', "请回应评论反馈要求", c.due_at,
                         target_type, target_id, data.get('customer_id'), content[:200])
    db.commit()
    db.refresh(c)
    return ok(_comment_dict(db, c), "评论成功")


@comment_router.post("/{comment_id}/reply", response_model=dict)
async def reply_comment(comment_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    c = db.query(RecordComment).filter(RecordComment.id == comment_id, RecordComment.is_deleted == 0).first()
    if not c:
        raise HTTPException(404, "评论不存在")
    if not c.requires_feedback:
        raise HTTPException(400, "该评论未要求反馈")
    if not me.is_superuser and c.feedback_user_id != me.id:
        raise HTTPException(403, "只有被要求反馈人可回应")
    text = (data.get('reply_content') or data.get('content') or '').strip()
    if not text:
        raise HTTPException(400, "回应内容不能为空")
    c.reply_content = text
    c.replied_at = datetime.now()
    c.feedback_status = 'replied'
    notify(db, c.commenter_id, 'feedback_reply', "评论反馈已回应",
           f"{me.real_name or me.username} 回应了你的评论：{text[:80]}", c.target_type, c.target_id)
    db.commit()
    return ok(_comment_dict(db, c), "已回应")


@comment_router.post("/{comment_id}/close", response_model=dict)
async def close_comment(comment_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    c = db.query(RecordComment).filter(RecordComment.id == comment_id, RecordComment.is_deleted == 0).first()
    if not c:
        raise HTTPException(404, "评论不存在")
    if not me.is_superuser and c.commenter_id != me.id:
        raise HTTPException(403, "只有评论人可关闭")
    c.feedback_status = 'closed'
    db.commit()
    return ok(_comment_dict(db, c), "已关闭")
