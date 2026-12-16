"""
数据备份路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.services.backup_service import get_backup_service, BackupService
from app.schemas import ResponseBase

router = APIRouter()


def get_current_user_id(token: str = Depends(oauth2_scheme)) -> int:
    """获取当前用户 ID"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的令牌"
        )
    return int(payload.get("sub"))


@router.post("", response_model=dict)
async def create_backup(
    backup_type: str = Query('full', description="备份类型：full-全量备份，incremental-增量备份"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建数据库备份"""
    backup_service = get_backup_service(db)
    backup = backup_service.create_backup(backup_type, current_user_id)
    
    return {
        "code": 200,
        "message": "备份创建成功",
        "data": {
            "id": backup.id,
            "backup_no": backup.backup_no,
            "status": backup.status
        }
    }


@router.get("", response_model=dict)
async def get_backups(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取备份列表"""
    backup_service = get_backup_service(db)
    result = backup_service.get_backup_list(page, page_size)
    
    items = []
    for backup in result['items']:
        items.append({
            "id": backup.id,
            "backup_no": backup.backup_no,
            "backup_type": backup.backup_type,
            "file_path": backup.file_path,
            "file_size": backup.file_size,
            "status": backup.status,
            "start_time": backup.start_time,
            "end_time": backup.end_time,
            "duration": backup.duration,
            "remark": backup.remark,
            "created_at": backup.created_at
        })
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "items": items,
            "total": result['total'],
            "page": result['page'],
            "page_size": result['page_size'],
            "total_pages": result['total_pages']
        }
    }


@router.get("/{backup_id}", response_model=dict)
async def get_backup(
    backup_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取备份详情"""
    backup_service = get_backup_service(db)
    result = backup_service.get_backup_list(1, 1)
    
    backup = None
    for b in result['items']:
        if b.id == backup_id:
            backup = b
            break
    
    if not backup:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="备份记录不存在"
        )
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": backup.id,
            "backup_no": backup.backup_no,
            "backup_type": backup.backup_type,
            "file_path": backup.file_path,
            "file_size": backup.file_size,
            "status": backup.status,
            "start_time": backup.start_time,
            "end_time": backup.end_time,
            "duration": backup.duration,
            "remark": backup.remark,
            "created_at": backup.created_at
        }
    }


@router.delete("/{backup_id}", response_model=dict)
async def delete_backup(
    backup_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除备份"""
    backup_service = get_backup_service(db)
    success = backup_service.delete_backup(backup_id)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="备份记录不存在"
        )
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }


@router.post("/{backup_id}/restore", response_model=dict)
async def restore_backup(
    backup_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """恢复备份"""
    backup_service = get_backup_service(db)
    result = backup_service.restore_backup(backup_id)
    
    if not result['success']:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result['message']
        )
    
    return {
        "code": 200,
        "message": result['message'],
        "data": None
    }
