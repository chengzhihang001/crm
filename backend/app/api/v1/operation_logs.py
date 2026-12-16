"""
操作日志路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional, List
from datetime import datetime, date, timedelta

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.operation_log import OperationLog
from app.models.user import User
from app.schemas import (
    OperationLogCreate, OperationLogResponse, OperationLogListResponse,
    OperationLogFilterParams, OperationStatistics
)

router = APIRouter()


def get_current_user_id(token: str = Depends(oauth2_scheme)) -> int:
    """获取当前用户ID"""
    payload = decode_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的令牌"
        )
    return int(payload.get("sub"))


@router.get("", response_model=dict)
async def get_operation_logs(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    user_id: Optional[int] = Query(None, description="用户ID"),
    operation_type: Optional[str] = Query(None, description="操作类型"),
    module: Optional[str] = Query(None, description="操作模块"),
    status: Optional[str] = Query(None, description="状态"),
    start_date: Optional[str] = Query(None, description="开始日期"),
    end_date: Optional[str] = Query(None, description="结束日期"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取操作日志列表"""
    query = db.query(OperationLog)
    
    # 应用筛选条件
    if keyword:
        query = query.filter(
            OperationLog.description.contains(keyword) |
            OperationLog.username.contains(keyword)
        )
    if user_id:
        query = query.filter(OperationLog.user_id == user_id)
    if operation_type:
        query = query.filter(OperationLog.operation_type == operation_type)
    if module:
        query = query.filter(OperationLog.module == module)
    if status:
        query = query.filter(OperationLog.status == status)
    if start_date:
        query = query.filter(OperationLog.created_at >= start_date)
    if end_date:
        query = query.filter(OperationLog.created_at <= end_date)
    
    # 统计总数
    total = query.count()
    
    # 分页
    logs = query.order_by(OperationLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    # 构建响应数据
    items = []
    for log in logs:
        items.append({
            "id": log.id,
            "user_id": log.user_id,
            "username": log.username,
            "operation_type": log.operation_type,
            "module": log.module,
            "description": log.description,
            "request_method": log.request_method,
            "request_url": log.request_url,
            "ip_address": log.ip_address,
            "execution_time": log.execution_time,
            "status": log.status,
            "error_message": log.error_message,
            "created_at": log.created_at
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
            "total_pages": total_pages
        }
    }


@router.post("", response_model=dict)
async def create_operation_log(
    data: OperationLogCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建操作日志"""
    log = OperationLog(
        user_id=data.user_id,
        username=data.username,
        operation_type=data.operation_type,
        module=data.module,
        description=data.description,
        request_method=data.request_method,
        request_url=data.request_url,
        request_params=data.request_params,
        ip_address=data.ip_address,
        status=data.status
    )
    
    db.add(log)
    db.commit()
    db.refresh(log)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": log.id,
            "created_at": log.created_at
        }
    }


@router.get("/statistics", response_model=dict)
async def get_operation_statistics(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取操作统计"""
    # 总操作数
    total_operations = db.query(func.count(OperationLog.id)).scalar()
    
    # 今日操作数
    today = date.today()
    today_operations = db.query(func.count(OperationLog.id)).filter(
        func.date(OperationLog.created_at) == today
    ).scalar()
    
    # 登录次数
    login_count = db.query(func.count(OperationLog.id)).filter(
        OperationLog.operation_type == "LOGIN"
    ).scalar()
    
    # 错误次数
    error_count = db.query(func.count(OperationLog.id)).filter(
        OperationLog.status == "failed"
    ).scalar()
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "total_operations": total_operations,
            "today_operations": today_operations,
            "login_count": login_count,
            "error_count": error_count
        }
    }


@router.delete("/cleanup", response_model=dict)
async def cleanup_operation_logs(
    days: int = Query(90, description="保留天数"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """清理旧的操作日志"""
    cutoff_date = datetime.now() - timedelta(days=days)
    
    # 删除指定日期之前的日志
    deleted_count = db.query(OperationLog).filter(
        OperationLog.created_at < cutoff_date
    ).delete(synchronize_session=False)
    
    db.commit()
    
    return {
        "code": 200,
        "message": "清理成功",
        "data": {
            "deleted_count": deleted_count,
            "retention_days": days
        }
    }
