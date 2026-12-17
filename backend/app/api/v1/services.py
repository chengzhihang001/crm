"""
服务管理路由
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from typing import Optional, List
from datetime import datetime
import json

from app.core.database import get_db
from app.core.security import oauth2_scheme, decode_token
from app.models.service import Service, ServiceTemplate, ServiceStage
from app.models.customer import Customer
from app.models.user import User
from app.api.common import apply_data_scope, check_scope_by_uid
from app.schemas import (
    ServiceCreate, ServiceUpdate, ServiceResponse, ServiceListResponse,
    ServiceTemplateCreate, ServiceTemplateResponse,
    UpdateStageStatusRequest, ServiceFilterParams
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
async def get_services(
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    customer_id: Optional[int] = Query(None, description="客户ID"),
    type: Optional[str] = Query(None, description="服务类型"),
    status: Optional[str] = Query(None, description="状态"),
    owner_id: Optional[int] = Query(None, description="负责人ID"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=1000, description="每页数量"),
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取服务列表"""
    query = db.query(Service).filter(Service.is_deleted == 0)
    me = db.query(User).filter(User.id == current_user_id).first()
    if me:
        query = apply_data_scope(query, Service, me)
    
    # 应用筛选条件
    if keyword:
        query = query.filter(Service.name.contains(keyword))
    if customer_id:
        query = query.filter(Service.customer_id == customer_id)
    if type:
        query = query.filter(Service.type == type)
    if status:
        query = query.filter(Service.status == status)
    if owner_id:
        query = query.filter(Service.owner_id == owner_id)
    
    # 统计总数
    total = query.count()
    
    # 分页
    services = query.order_by(Service.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    
    # 构建响应数据
    items = []
    for service in services:
        customer = db.query(Customer).filter(Customer.id == service.customer_id).first()
        customer_info = None
        if customer:
            customer_info = {
                "id": customer.id,
                "name": customer.name,
                "contact_name": customer.contact_name,
                "contact_phone": customer.contact_phone,
                "level": customer.level
            }
        
        owner = None
        if service.owner_id:
            owner_user = db.query(User).filter(User.id == service.owner_id).first()
            if owner_user:
                owner = {"id": owner_user.id, "real_name": owner_user.real_name}
        
        items.append({
            "id": service.id,
            "service_no": service.service_no,
            "name": service.name,
            "type": service.type,
            "status": service.status,
            "cost": float(service.cost) if service.cost else None,
            "paid_amount": float(service.paid_amount),
            "progress": service.progress,
            "customer": customer_info,
            "owner": owner,
            "start_date": service.start_date,
            "end_date": service.end_date,
            "created_at": service.created_at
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
async def create_service(
    data: ServiceCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建服务"""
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
    
    # 生成服务编号
    count = db.query(func.count(Service.id)).scalar()
    service_no = f"S{datetime.now().strftime('%Y%m%d')}{count + 1:04d}"
    
    # 创建服务
    service = Service(
        service_no=service_no,
        customer_id=data.customer_id,
        name=data.name,
        type=data.type,
        template_id=data.template_id,
        contract_id=data.contract_id,
        cost=data.cost,
        start_date=data.start_date,
        end_date=data.end_date,
        description=data.description,
        owner_id=current_user_id,
        created_by=current_user_id,
        updated_by=current_user_id
    )
    
    db.add(service)
    db.commit()
    db.refresh(service)
    
    # 如果有模板，创建服务节点
    if data.template_id:
        template = db.query(ServiceTemplate).filter(
            ServiceTemplate.id == data.template_id,
            ServiceTemplate.is_deleted == 0
        ).first()
        
        if template and template.stages_config:
            try:
                stages_config = json.loads(template.stages_config)
                for idx, stage_config in enumerate(stages_config):
                    stage = ServiceStage(
                        service_id=service.id,
                        name=stage_config.get("name", f"阶段{idx + 1}"),
                        sort_order=idx,
                        description=stage_config.get("description")
                    )
                    db.add(stage)
                db.commit()
            except json.JSONDecodeError:
                pass
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": service.id,
            "service_no": service.service_no,
            "name": service.name,
            "status": service.status,
            "progress": service.progress,
            "created_at": service.created_at
        }
    }


@router.get("/{service_id}", response_model=dict)
async def get_service(
    service_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取服务详情"""
    service = db.query(Service).filter(
        Service.id == service_id,
        Service.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'service', service, '服务单')
    
    if not service:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="服务不存在"
        )
    
    customer = db.query(Customer).filter(Customer.id == service.customer_id).first()
    customer_info = None
    if customer:
        customer_info = {
            "id": customer.id,
            "name": customer.name,
            "contact_name": customer.contact_name,
            "contact_phone": customer.contact_phone,
            "level": customer.level
        }
    
    owner = None
    if service.owner_id:
        owner_user = db.query(User).filter(User.id == service.owner_id).first()
        if owner_user:
            owner = {"id": owner_user.id, "real_name": owner_user.real_name}
    
    # 获取节点列表
    stages = db.query(ServiceStage).filter(
        ServiceStage.service_id == service_id
    ).order_by(ServiceStage.sort_order).all()
    
    stages_list = []
    for stage in stages:
        stages_list.append({
            "id": stage.id,
            "name": stage.name,
            "sort_order": stage.sort_order,
            "status": stage.status,
            "start_date": stage.start_date,
            "end_date": stage.end_date,
            "description": stage.description,
            "completed_at": stage.completed_at
        })
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "id": service.id,
            "service_no": service.service_no,
            "name": service.name,
            "type": service.type,
            "status": service.status,
            "cost": float(service.cost) if service.cost else None,
            "paid_amount": float(service.paid_amount),
            "progress": service.progress,
            "customer": customer_info,
            "owner": owner,
            "stages": stages_list,
            "start_date": service.start_date,
            "end_date": service.end_date,
            "description": service.description,
            "created_at": service.created_at,
            "updated_at": service.updated_at
        }
    }


@router.put("/{service_id}", response_model=dict)
async def update_service(
    service_id: int,
    data: ServiceUpdate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新服务"""
    service = db.query(Service).filter(
        Service.id == service_id,
        Service.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'service', service, '服务单')
    
    if not service:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="服务不存在"
        )
    
    # 更新字段
    update_data = data.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        if value is not None:
            setattr(service, field, value)
    
    service.updated_by = current_user_id
    service.updated_at = datetime.now()
    
    db.commit()
    db.refresh(service)
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "id": service.id,
            "updated_at": service.updated_at
        }
    }


@router.delete("/{service_id}", response_model=dict)
async def delete_service(
    service_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """删除服务"""
    service = db.query(Service).filter(
        Service.id == service_id,
        Service.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'service', service, '服务单')
    
    if not service:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="服务不存在"
        )
    
    service.is_deleted = 1
    service.updated_by = current_user_id
    service.updated_at = datetime.now()
    
    db.commit()
    
    return {
        "code": 200,
        "message": "删除成功",
        "data": None
    }


@router.get("/{service_id}/progress", response_model=dict)
async def get_service_progress(
    service_id: int,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取服务进度"""
    service = db.query(Service).filter(
        Service.id == service_id,
        Service.is_deleted == 0
    ).first()
    check_scope_by_uid(db, current_user_id, 'service', service, '服务单')
    
    if not service:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="服务不存在"
        )
    
    customer = db.query(Customer).filter(Customer.id == service.customer_id).first()
    customer_info = None
    if customer:
        customer_info = {
            "id": customer.id,
            "name": customer.name,
            "contact_name": customer.contact_name,
            "contact_phone": customer.contact_phone,
            "level": customer.level
        }
    
    owner = None
    if service.owner_id:
        owner_user = db.query(User).filter(User.id == service.owner_id).first()
        if owner_user:
            owner = {"id": owner_user.id, "real_name": owner_user.real_name}
    
    # 获取节点列表
    stages = db.query(ServiceStage).filter(
        ServiceStage.service_id == service_id
    ).order_by(ServiceStage.sort_order).all()
    
    stages_list = []
    current_stage = None
    completed_count = 0
    
    for stage in stages:
        stage_data = {
            "name": stage.name,
            "status": stage.status,
            "completed_at": stage.completed_at
        }
        stages_list.append(stage_data)
        
        if stage.status == "processing" and not current_stage:
            current_stage = stage_data
        if stage.status == "completed":
            completed_count += 1
    
    if not current_stage and stages_list:
        for stage in reversed(stages_list):
            if stage["status"] == "completed":
                current_stage = stage
                break
    
    statistics = {
        "total_stages": len(stages_list),
        "completed_stages": completed_count,
        "remaining_stages": len(stages_list) - completed_count
    }
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": {
            "service_id": service.id,
            "service_no": service.service_no,
            "service_name": service.name,
            "status": service.status,
            "overall_progress": service.progress,
            "cost": float(service.cost) if service.cost else None,
            "paid_amount": float(service.paid_amount),
            "customer": customer_info,
            "current_stage": current_stage,
            "stages": stages_list,
            "statistics": statistics,
            "owner": owner
        }
    }


@router.put("/{service_id}/stages/{stage_id}", response_model=dict)
async def update_stage_status(
    service_id: int,
    stage_id: int,
    data: UpdateStageStatusRequest,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """更新节点状态"""
    stage = db.query(ServiceStage).filter(
        ServiceStage.id == stage_id,
        ServiceStage.service_id == service_id
    ).first()
    
    if not stage:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="节点不存在"
        )
    check_scope_by_uid(db, current_user_id, 'service',
                       db.query(Service).filter(Service.id == service_id).first(), '服务单')
    
    old_status = stage.status
    stage.status = data.status
    
    if data.status == "completed" and old_status != "completed":
        stage.completed_at = datetime.now()
        stage.completed_by = current_user_id
    elif data.status != "completed":
        stage.completed_at = None
        stage.completed_by = None
    
    stage.updated_at = datetime.now()
    
    db.commit()
    
    # 更新服务进度
    service = db.query(Service).filter(Service.id == service_id).first()
    if service:
        stages = db.query(ServiceStage).filter(ServiceStage.service_id == service_id).all()
        total = len(stages)
        completed = sum(1 for s in stages if s.status == "completed")
        service.progress = int((completed / total * 100)) if total > 0 else 0
        
        # 更新服务状态
        if completed == total and total > 0:
            service.status = "completed"
        elif completed > 0:
            service.status = "processing"
        
        db.commit()
    
    return {
        "code": 200,
        "message": "更新成功",
        "data": {
            "stage_id": stage.id,
            "status": stage.status,
            "completed_at": stage.completed_at
        }
    }


# 服务模板管理
@router.get("/templates/list", response_model=dict)
async def get_service_templates(
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """获取服务模板列表"""
    templates = db.query(ServiceTemplate).filter(
        ServiceTemplate.is_deleted == 0,
        ServiceTemplate.status == 1
    ).all()
    
    items = []
    for template in templates:
        items.append({
            "id": template.id,
            "name": template.name,
            "type": template.type,
            "description": template.description
        })
    
    return {
        "code": 200,
        "message": "查询成功",
        "data": items
    }


@router.post("/templates", response_model=dict)
async def create_service_template(
    data: ServiceTemplateCreate,
    db: Session = Depends(get_db),
    current_user_id: int = Depends(get_current_user_id)
):
    """创建服务模板"""
    # 检查模板名是否已存在
    existing = db.query(ServiceTemplate).filter(
        ServiceTemplate.name == data.name,
        ServiceTemplate.is_deleted == 0
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="模板名称已存在"
        )
    
    template = ServiceTemplate(
        name=data.name,
        type=data.type,
        description=data.description,
        stages_config=data.stages_config or "[]"
    )
    
    db.add(template)
    db.commit()
    db.refresh(template)
    
    return {
        "code": 200,
        "message": "创建成功",
        "data": {
            "id": template.id,
            "name": template.name
        }
    }
