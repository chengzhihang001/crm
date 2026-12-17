"""
统一附件：按业务类型+业务ID 挂到客户/联系人/合同/服务单/节点/案件/收款/费用/付款等
"""
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, d, get_me, get_uid, resolve_scoped_target
from app.models.customer_ext import Attachment
from app.models.user import User

router = APIRouter()  # -> /attachments

BACKEND_DIR = Path(__file__).resolve().parents[3]
UPLOAD_ROOT = BACKEND_DIR / '_runtime' / 'uploads'
ALLOWED_TYPES = {'customer', 'contact', 'contract', 'service', 'service_stage', 'case', 'payment',
                 'expense', 'payout', 'approval', 'partner', 'follow_record', 'case_note'}


def _dict(a: Attachment, db=None):
    return {
        "id": a.id, "entity_type": a.entity_type, "entity_id": a.entity_id,
        "file_name": a.file_name, "file_path": a.file_path, "file_url": a.file_url,
        "file_size": a.file_size, "mime_type": a.mime_type, "remark": a.remark,
        "uploaded_by": a.uploaded_by, "created_at": d(a.created_at),
    }


@router.get("", response_model=dict)
async def list_attachments(entity_type: str = Query(...), entity_id: int = Query(...),
                           db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    resolve_scoped_target(db, db.query(User).filter(User.id == uid).first(), entity_type, entity_id)
    rows = db.query(Attachment).filter(
        Attachment.entity_type == entity_type, Attachment.entity_id == entity_id,
        Attachment.is_deleted == 0
    ).order_by(Attachment.id.desc()).all()
    return ok([_dict(a) for a in rows])


@router.post("/upload", response_model=dict)
async def upload_attachment(entity_type: str = Form(...), entity_id: int = Form(...),
                            file: UploadFile = File(...), remark: str = Form(None),
                            db: Session = Depends(get_db), me: User = Depends(get_me)):
    if entity_type not in ALLOWED_TYPES:
        raise HTTPException(400, f"不支持的业务类型：{entity_type}")
    if not file or not file.filename:
        raise HTTPException(400, "请选择文件")
    resolve_scoped_target(db, me, entity_type, entity_id)
    suffix = os.path.splitext(file.filename)[1][:20]
    stored_name = f"{uuid.uuid4().hex}{suffix}"
    target_dir = UPLOAD_ROOT / entity_type / str(entity_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / stored_name
    content = await file.read()
    with open(target_path, 'wb') as f:
        f.write(content)
    a = Attachment(
        entity_type=entity_type, entity_id=entity_id, file_name=file.filename,
        file_path=str(target_path).replace('\\', '/'),
        file_url=f"/uploads/{entity_type}/{entity_id}/{stored_name}",
        file_size=len(content), mime_type=file.content_type, remark=remark, uploaded_by=me.id,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return ok(_dict(a), "上传成功")


@router.post("/link", response_model=dict)
async def link_attachment(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    if data.get('entity_type') not in ALLOWED_TYPES or not data.get('entity_id') or not data.get('file_name'):
        raise HTTPException(400, "缺少附件信息")
    resolve_scoped_target(db, me, data['entity_type'], int(data['entity_id']))
    a = Attachment(
        entity_type=data['entity_type'], entity_id=int(data['entity_id']),
        file_name=data['file_name'], file_path=data.get('file_path'),
        file_url=data.get('file_url'), file_size=data.get('file_size'),
        mime_type=data.get('mime_type'), remark=data.get('remark'), uploaded_by=me.id,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return ok(_dict(a), "已关联附件")


@router.delete("/{attachment_id}", response_model=dict)
async def delete_attachment(attachment_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    a = db.query(Attachment).filter(Attachment.id == attachment_id, Attachment.is_deleted == 0).first()
    if not a:
        raise HTTPException(404, "附件不存在")
    resolve_scoped_target(db, me, a.entity_type, a.entity_id)
    a.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")
