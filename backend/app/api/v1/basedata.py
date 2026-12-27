"""
基础数据路由（主表定稿新增）：部门 / 我方主体 / 合作方 / 法院 / 渠道 / 业务线 /
通用字典 / 公海规则 / 自动编号前缀，以及统一下拉 options
"""
from datetime import datetime
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.api.common import ok, num, d, get_me, get_uid, next_no, set_rule, log_change
from app.models.basedata import (
    Department, LegalEntity, Partner, Court, Channel, BusinessLine, DictItem,
    PoolRule, CodeSequence,
)
from app.models.user import User, Role
from app.models.customer import Customer

router = APIRouter()


def to_dict(obj, exclude=('is_deleted',)):
    out = {}
    for c in obj.__table__.columns:
        if c.name in exclude:
            continue
        v = getattr(obj, c.name)
        if hasattr(v, 'isoformat'):
            out[c.name] = d(v)
        else:
            out[c.name] = num(v)
    return out


def _body(data: dict, fields: list, required: list = None):
    """从请求体挑出允许写入的字段并做必填校验"""
    if required:
        for f in required:
            v = data.get(f)
            if v is None or (isinstance(v, str) and not v.strip()):
                raise HTTPException(status_code=400, detail=f"缺少必填字段：{f}")
    return {k: data.get(k) for k in fields if k in data}


# ============================ 审计辅助 ============================
_BD_LABELS = {
    'name': '名称', 'code': '编码', 'parent_id': '上级ID', 'leader_id': '负责人ID',
    'sort_order': '排序', 'status': '状态', 'remark': '备注', 'label': '显示名称',
    'dict_type': '字典分类', 'color': '颜色', 'partner_types': '合作方类型',
    'contact_name': '联系人', 'phone': '联系电话', 'email': '邮箱', 'address': '地址',
    'province': '省份', 'city': '城市', 'district': '区县', 'court_level': '法院级别',
    'website': '网址', 'short_name': '简称', 'tax_no': '税号', 'legal_rep': '法定代表人',
    'bank_name': '开户行', 'bank_account': '银行账号', 'is_default': '是否默认',
    'referrer_kind': '介绍人类型', 'referrer_id': '介绍人ID',
    'default_owner_id': '默认负责人ID', 'default_dept_id': '默认部门ID', 'is_deleted': '是否删除',
}

_DEPT_FIELDS = ['name', 'code', 'parent_id', 'leader_id', 'sort_order', 'status', 'remark']
_LEGAL_FIELDS = ['code', 'name', 'short_name', 'tax_no', 'legal_rep', 'bank_name', 'bank_account',
                 'address', 'phone', 'is_default', 'sort_order', 'status', 'remark']
_PARTNER_FIELDS = ['name', 'partner_types', 'contact_name', 'phone', 'email', 'address', 'remark']
_COURT_FIELDS = ['name', 'code', 'province', 'city', 'district', 'court_level', 'address',
                 'phone', 'website', 'sort_order', 'status', 'remark']
_CHANNEL_FIELDS = ['code', 'name', 'parent_id', 'referrer_kind', 'referrer_id',
                   'default_owner_id', 'default_dept_id', 'sort_order', 'status', 'remark']
_BIZ_LINE_FIELDS = ['code', 'name', 'sort_order', 'status', 'remark']
_DICT_FIELDS = ['dict_type', 'code', 'label', 'color', 'sort_order', 'status', 'remark']


def _snap(obj: Any, fields: list[str]) -> dict:
    """提取指定业务字段的快照（复用 to_dict 完成日期/数值序列化）。

    Args:
        obj: ORM 对象。
        fields: 需纳入审计的字段名列表。

    Returns:
        dict: 字段名到序列化值的映射。
    """
    full = to_dict(obj)
    return {k: full.get(k) for k in fields}


def _audit_bd(db: Session, user_id: int, action: str, entity_cn: str, obj: Any,
              fields: list[str], before: Optional[dict] = None) -> None:
    """写入 basedata 审计日志（module='basedata'，随当前事务一起提交，不单独 commit）。

    Args:
        db: 数据库会话。
        user_id: 操作人用户 ID。
        action: 操作类型（CREATE / UPDATE / DELETE）。
        entity_cn: 业务对象中文名称（如 部门、字典项）。
        obj: 当前 ORM 对象。
        fields: 参与快照对比的业务字段列表。
        before: 变更前快照（CREATE 时为 None）。
    """
    verb = {'CREATE': '新增', 'UPDATE': '修改', 'DELETE': '删除'}.get(action, action)
    obj_id = getattr(obj, 'id', None)
    name = (getattr(obj, 'name', None) or getattr(obj, 'label', None)
            or getattr(obj, 'code', None) or f"#{obj_id}")
    summary = f"{verb}{entity_cn}：{name}（ID {obj_id}）"
    if action == 'CREATE':
        log_change(db, user_id, 'basedata', action, summary,
                   before=None, after=_snap(obj, fields), labels=_BD_LABELS)
    elif action == 'UPDATE':
        log_change(db, user_id, 'basedata', action, summary,
                   before=before or {}, after=_snap(obj, fields), labels=_BD_LABELS)
    else:
        base = dict(before or _snap(obj, fields))
        log_change(db, user_id, 'basedata', action, summary,
                   before={**base, 'is_deleted': 0}, after={**base, 'is_deleted': 1}, labels=_BD_LABELS)


# ============================ 统一 options ============================
@router.get("/options", response_model=dict)
async def get_options(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    """前端所有下拉选项（字典、部门、主体、渠道、业务线、人员、角色、规则）"""
    def simple(model, order_col=None, extra=None):
        q = db.query(model).filter(model.is_deleted == 0) if hasattr(model, 'is_deleted') else db.query(model)
        if hasattr(model, 'status'):
            q = q.filter(model.status == 1)
        col = order_col or getattr(model, 'sort_order', None) or getattr(model, 'id')
        rows = q.order_by(col).all()
        out = []
        for r in rows:
            item = to_dict(r)
            if extra:
                item.update(extra(r))
            out.append(item)
        return out

    dict_rows = db.query(DictItem).filter(
        DictItem.is_deleted == 0, DictItem.status == 1
    ).order_by(DictItem.dict_type, DictItem.sort_order, DictItem.id).all()
    dicts = {}
    for r in dict_rows:
        if r.dict_type == 'code_prefix':
            continue
        dicts.setdefault(r.dict_type, []).append(
            {"code": r.code, "label": r.label, "color": r.color, "id": r.id}
        )

    users = [{"id": u.id, "username": u.username, "real_name": u.real_name or u.username,
              "dept_id": u.dept_id, "department": u.department, "position": u.position}
             for u in db.query(User).filter(User.is_deleted == 0, User.status == 1).order_by(User.id).all()]
    roles = [{"id": r.id, "name": r.name, "code": r.code}
             for r in db.query(Role).filter(Role.is_deleted == 0, Role.status == 1).all()]
    rules = {r.rule_key: r.rule_value for r in db.query(PoolRule).all()}
    prefixes = [{"key": i.code, "prefix": i.label}
                for i in db.query(DictItem).filter(
                    DictItem.dict_type == 'code_prefix', DictItem.is_deleted == 0
                ).order_by(DictItem.id).all()]

    return ok({
        "departments": simple(Department),
        "legal_entities": simple(LegalEntity),
        "partners": simple(Partner),
        "courts": simple(Court),
        "channels": simple(Channel),
        "business_lines": simple(BusinessLine),
        "dicts": dicts,
        "users": users,
        "roles": roles,
        "pool_rules": rules,
        "prefixes": prefixes,
    })


# ============================ 部门 ============================
@router.get("/departments", response_model=dict)
async def list_departments(keyword: Optional[str] = None, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(Department).filter(Department.is_deleted == 0)
    if keyword:
        q = q.filter(Department.name.contains(keyword))
    rows = q.order_by(Department.sort_order, Department.id).all()
    names = {u.id: u.real_name or u.username for u in db.query(User).all()}
    items = []
    for r in rows:
        x = to_dict(r)
        x['leader_name'] = names.get(r.leader_id, '')
        items.append(x)
    return ok(items)


@router.post("/departments", response_model=dict)
async def create_department(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    vals = _body(data, ['name', 'code', 'parent_id', 'leader_id', 'sort_order', 'status', 'remark'], ['name'])
    obj = Department(**vals)
    db.add(obj)
    db.flush()
    _audit_bd(db, me.id, 'CREATE', '部门', obj, _DEPT_FIELDS)
    db.commit()
    db.refresh(obj)
    return ok(to_dict(obj), "创建成功")


@router.put("/departments/{id}", response_model=dict)
async def update_department(id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Department).filter(Department.id == id, Department.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "部门不存在")
    before = _snap(obj, _DEPT_FIELDS)
    for k, v in _body(data, ['name', 'code', 'parent_id', 'leader_id', 'sort_order', 'status', 'remark']).items():
        setattr(obj, k, v)
    _audit_bd(db, me.id, 'UPDATE', '部门', obj, _DEPT_FIELDS, before=before)
    db.commit()
    return ok(to_dict(obj), "更新成功")


@router.delete("/departments/{id}", response_model=dict)
async def delete_department(id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Department).filter(Department.id == id, Department.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "部门不存在")
    if db.query(User).filter(User.dept_id == id, User.is_deleted == 0).count() > 0:
        raise HTTPException(400, "该部门下仍有用户，先调整用户部门")
    before = _snap(obj, _DEPT_FIELDS)
    obj.is_deleted = 1
    _audit_bd(db, me.id, 'DELETE', '部门', obj, _DEPT_FIELDS, before=before)
    db.commit()
    return ok(None, "删除成功")


# ============================ 我方签约主体 ============================
@router.get("/legal-entities", response_model=dict)
async def list_entities(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(LegalEntity).filter(LegalEntity.is_deleted == 0).order_by(LegalEntity.sort_order, LegalEntity.id).all()
    return ok([to_dict(r) for r in rows])


@router.post("/legal-entities", response_model=dict)
async def create_entity(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    vals = _body(data, ['code', 'name', 'short_name', 'tax_no', 'legal_rep', 'bank_name', 'bank_account',
                        'address', 'phone', 'is_default', 'sort_order', 'status', 'remark'], ['code', 'name'])
    if db.query(LegalEntity).filter(LegalEntity.code == vals['code'], LegalEntity.is_deleted == 0).first():
        raise HTTPException(400, "主体编码已存在")
    obj = LegalEntity(**vals)
    db.add(obj)
    db.flush()
    _audit_bd(db, me.id, 'CREATE', '我方主体', obj, _LEGAL_FIELDS)
    db.commit()
    db.refresh(obj)
    return ok(to_dict(obj), "创建成功")


@router.put("/legal-entities/{id}", response_model=dict)
async def update_entity(id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(LegalEntity).filter(LegalEntity.id == id, LegalEntity.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "主体不存在")
    before = _snap(obj, _LEGAL_FIELDS)
    for k, v in _body(data, ['code', 'name', 'short_name', 'tax_no', 'legal_rep', 'bank_name', 'bank_account',
                             'address', 'phone', 'is_default', 'sort_order', 'status', 'remark']).items():
        setattr(obj, k, v)
    _audit_bd(db, me.id, 'UPDATE', '我方主体', obj, _LEGAL_FIELDS, before=before)
    db.commit()
    return ok(to_dict(obj), "更新成功")


@router.delete("/legal-entities/{id}", response_model=dict)
async def delete_entity(id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(LegalEntity).filter(LegalEntity.id == id, LegalEntity.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "主体不存在")
    before = _snap(obj, _LEGAL_FIELDS)
    obj.is_deleted = 1
    _audit_bd(db, me.id, 'DELETE', '我方主体', obj, _LEGAL_FIELDS, before=before)
    db.commit()
    return ok(None, "删除成功")


# ============================ 合作方 / 介绍人 / 供应商 ============================
@router.get("/partners", response_model=dict)
async def list_partners(keyword: Optional[str] = None, partner_type: Optional[str] = None,
                        db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(Partner).filter(Partner.is_deleted == 0)
    if keyword:
        q = q.filter(Partner.name.contains(keyword))
    rows = q.order_by(Partner.id.desc()).all()
    items = []
    for r in rows:
        types = r.partner_types if isinstance(r.partner_types, list) else []
        if partner_type and partner_type not in types:
            continue
        x = to_dict(r)
        x['partner_types'] = types
        items.append(x)
    return ok(items)


@router.post("/partners", response_model=dict)
async def create_partner(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    vals = _body(data, ['name', 'partner_types', 'contact_name', 'phone', 'email', 'address', 'remark'],
                 ['name'])
    types = vals.get('partner_types') or ['partner']
    if isinstance(types, str):
        types = [x.strip() for x in types.split(',') if x.strip()]
    vals['partner_types'] = types
    vals['partner_no'] = next_no(db, 'partner')
    vals['created_by'] = me.id
    vals['updated_by'] = me.id
    obj = Partner(**vals)
    db.add(obj)
    db.flush()
    _audit_bd(db, me.id, 'CREATE', '合作方', obj, _PARTNER_FIELDS)
    db.commit()
    db.refresh(obj)
    return ok(to_dict(obj), "创建成功")


@router.put("/partners/{id}", response_model=dict)
async def update_partner(id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Partner).filter(Partner.id == id, Partner.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "合作方不存在")
    before = _snap(obj, _PARTNER_FIELDS)
    vals = _body(data, ['name', 'partner_types', 'contact_name', 'phone', 'email', 'address', 'remark'])
    if 'partner_types' in vals:
        t = vals['partner_types'] or []
        if isinstance(t, str):
            t = [x.strip() for x in t.split(',') if x.strip()]
        vals['partner_types'] = t
    for k, v in vals.items():
        setattr(obj, k, v)
    obj.updated_by = me.id
    _audit_bd(db, me.id, 'UPDATE', '合作方', obj, _PARTNER_FIELDS, before=before)
    db.commit()
    return ok(to_dict(obj), "更新成功")


@router.delete("/partners/{id}", response_model=dict)
async def delete_partner(id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Partner).filter(Partner.id == id, Partner.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "合作方不存在")
    before = _snap(obj, _PARTNER_FIELDS)
    obj.is_deleted = 1
    _audit_bd(db, me.id, 'DELETE', '合作方', obj, _PARTNER_FIELDS, before=before)
    db.commit()
    return ok(None, "删除成功")


# ============================ 法院字典 ============================
@router.get("/courts", response_model=dict)
async def list_courts(keyword: Optional[str] = None, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(Court).filter(Court.is_deleted == 0)
    if keyword:
        q = q.filter(Court.name.contains(keyword))
    rows = q.order_by(Court.sort_order, Court.id).all()
    return ok([to_dict(r) for r in rows])


@router.post("/courts", response_model=dict)
async def create_court(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    vals = _body(data, ['name', 'code', 'province', 'city', 'district', 'court_level', 'address',
                        'phone', 'website', 'sort_order', 'status', 'remark'], ['name'])
    exist = db.query(Court).filter(Court.name == vals['name'], Court.is_deleted == 0).first()
    if exist:
        raise HTTPException(400, "法院已存在")
    obj = Court(**vals)
    db.add(obj)
    db.flush()
    _audit_bd(db, me.id, 'CREATE', '法院', obj, _COURT_FIELDS)
    db.commit()
    db.refresh(obj)
    return ok(to_dict(obj), "创建成功")


@router.put("/courts/{id}", response_model=dict)
async def update_court(id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Court).filter(Court.id == id, Court.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "法院不存在")
    before = _snap(obj, _COURT_FIELDS)
    for k, v in _body(data, ['name', 'code', 'province', 'city', 'district', 'court_level', 'address',
                             'phone', 'website', 'sort_order', 'status', 'remark']).items():
        setattr(obj, k, v)
    _audit_bd(db, me.id, 'UPDATE', '法院', obj, _COURT_FIELDS, before=before)
    db.commit()
    return ok(to_dict(obj), "更新成功")


@router.delete("/courts/{id}", response_model=dict)
async def delete_court(id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Court).filter(Court.id == id, Court.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "法院不存在")
    before = _snap(obj, _COURT_FIELDS)
    obj.is_deleted = 1
    _audit_bd(db, me.id, 'DELETE', '法院', obj, _COURT_FIELDS, before=before)
    db.commit()
    return ok(None, "删除成功")


# ============================ 获客渠道 ============================
@router.get("/channels", response_model=dict)
async def list_channels(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(Channel).filter(Channel.is_deleted == 0).order_by(Channel.sort_order, Channel.id).all()
    return ok([to_dict(r) for r in rows])


@router.post("/channels", response_model=dict)
async def create_channel(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    vals = _body(data, ['code', 'name', 'parent_id', 'referrer_kind', 'referrer_id',
                        'default_owner_id', 'default_dept_id', 'sort_order', 'status', 'remark'],
                 ['code', 'name'])
    if db.query(Channel).filter(Channel.code == vals['code'], Channel.is_deleted == 0).first():
        raise HTTPException(400, "渠道编码已存在")
    obj = Channel(**vals)
    db.add(obj)
    db.flush()
    _audit_bd(db, me.id, 'CREATE', '获客渠道', obj, _CHANNEL_FIELDS)
    db.commit()
    db.refresh(obj)
    return ok(to_dict(obj), "创建成功")


@router.put("/channels/{id}", response_model=dict)
async def update_channel(id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Channel).filter(Channel.id == id, Channel.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "渠道不存在")
    before = _snap(obj, _CHANNEL_FIELDS)
    for k, v in _body(data, ['code', 'name', 'parent_id', 'referrer_kind', 'referrer_id',
                             'default_owner_id', 'default_dept_id', 'sort_order', 'status', 'remark']).items():
        setattr(obj, k, v)
    _audit_bd(db, me.id, 'UPDATE', '获客渠道', obj, _CHANNEL_FIELDS, before=before)
    db.commit()
    return ok(to_dict(obj), "更新成功")


@router.delete("/channels/{id}", response_model=dict)
async def delete_channel(id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(Channel).filter(Channel.id == id, Channel.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "渠道不存在")
    before = _snap(obj, _CHANNEL_FIELDS)
    obj.is_deleted = 1
    _audit_bd(db, me.id, 'DELETE', '获客渠道', obj, _CHANNEL_FIELDS, before=before)
    db.commit()
    return ok(None, "删除成功")


# ============================ 业务线 ============================
@router.get("/business-lines", response_model=dict)
async def list_business_lines(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(BusinessLine).filter(BusinessLine.is_deleted == 0).order_by(BusinessLine.sort_order, BusinessLine.id).all()
    return ok([to_dict(r) for r in rows])


@router.post("/business-lines", response_model=dict)
async def create_business_line(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    vals = _body(data, ['code', 'name', 'sort_order', 'status', 'remark'], ['code', 'name'])
    if db.query(BusinessLine).filter(BusinessLine.code == vals['code'], BusinessLine.is_deleted == 0).first():
        raise HTTPException(400, "业务线编码已存在")
    obj = BusinessLine(**vals)
    db.add(obj)
    db.flush()
    _audit_bd(db, me.id, 'CREATE', '业务线', obj, _BIZ_LINE_FIELDS)
    db.commit()
    db.refresh(obj)
    return ok(to_dict(obj), "创建成功")


@router.put("/business-lines/{id}", response_model=dict)
async def update_business_line(id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(BusinessLine).filter(BusinessLine.id == id, BusinessLine.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "业务线不存在")
    before = _snap(obj, _BIZ_LINE_FIELDS)
    for k, v in _body(data, ['code', 'name', 'sort_order', 'status', 'remark']).items():
        setattr(obj, k, v)
    _audit_bd(db, me.id, 'UPDATE', '业务线', obj, _BIZ_LINE_FIELDS, before=before)
    db.commit()
    return ok(to_dict(obj), "更新成功")


@router.delete("/business-lines/{id}", response_model=dict)
async def delete_business_line(id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(BusinessLine).filter(BusinessLine.id == id, BusinessLine.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "业务线不存在")
    before = _snap(obj, _BIZ_LINE_FIELDS)
    obj.is_deleted = 1
    _audit_bd(db, me.id, 'DELETE', '业务线', obj, _BIZ_LINE_FIELDS, before=before)
    db.commit()
    return ok(None, "删除成功")


# ============================ 通用字典 ============================
@router.get("/dict-items", response_model=dict)
async def list_dict_items(dict_type: Optional[str] = None, db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    q = db.query(DictItem).filter(DictItem.is_deleted == 0)
    if dict_type:
        q = q.filter(DictItem.dict_type == dict_type)
    rows = q.order_by(DictItem.dict_type, DictItem.sort_order, DictItem.id).all()
    return ok([to_dict(r) for r in rows])


@router.post("/dict-items", response_model=dict)
async def create_dict_item(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    vals = _body(data, ['dict_type', 'code', 'label', 'color', 'sort_order', 'status', 'remark'],
                 ['dict_type', 'code', 'label'])
    exist = db.query(DictItem).filter(DictItem.dict_type == vals['dict_type'], DictItem.code == vals['code'],
                                      DictItem.is_deleted == 0).first()
    if exist:
        raise HTTPException(400, "该字典分类下编码已存在")
    obj = DictItem(**vals)
    db.add(obj)
    db.flush()
    _audit_bd(db, me.id, 'CREATE', '字典项', obj, _DICT_FIELDS)
    db.commit()
    db.refresh(obj)
    return ok(to_dict(obj), "创建成功")


@router.put("/dict-items/{id}", response_model=dict)
async def update_dict_item(id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(DictItem).filter(DictItem.id == id, DictItem.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "字典项不存在")
    before = _snap(obj, _DICT_FIELDS)
    for k, v in _body(data, ['label', 'color', 'sort_order', 'status', 'remark']).items():
        setattr(obj, k, v)
    _audit_bd(db, me.id, 'UPDATE', '字典项', obj, _DICT_FIELDS, before=before)
    db.commit()
    return ok(to_dict(obj), "更新成功")


@router.delete("/dict-items/{id}", response_model=dict)
async def delete_dict_item(id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(DictItem).filter(DictItem.id == id, DictItem.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "字典项不存在")
    before = _snap(obj, _DICT_FIELDS)
    obj.is_deleted = 1
    _audit_bd(db, me.id, 'DELETE', '字典项', obj, _DICT_FIELDS, before=before)
    db.commit()
    return ok(None, "删除成功")


# ============================ 公海/划转规则 ============================
@router.get("/pool-rules", response_model=dict)
async def list_pool_rules(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    rows = db.query(PoolRule).order_by(PoolRule.id).all()
    return ok({"items": [to_dict(r) for r in rows], "map": {r.rule_key: r.rule_value for r in rows}})


@router.put("/pool-rules", response_model=dict)
async def update_pool_rules(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    values = data.get('rules') if isinstance(data.get('rules'), dict) else data
    target_keys = [k for k in (values or {}) if isinstance(k, str) and k != 'rules']
    before_map = {
        r.rule_key: r.rule_value
        for r in db.query(PoolRule).filter(PoolRule.rule_key.in_(target_keys)).all()
    } if target_keys else {}
    updated = []
    for key, val in (values or {}).items():
        if key in ('rules',):
            continue
        try:
            int(val)
        except (TypeError, ValueError):
            raise HTTPException(400, f"规则 {key} 的值必须为整数")
        set_rule(db, key, int(val), me.id)
        updated.append(key)
    after_map = {k: str(int(values[k])) for k in updated}
    before_snap = {k: before_map.get(k) for k in updated}
    log_change(db, me.id, 'basedata', 'UPDATE',
               f"修改公海/划转规则：{', '.join(updated)}" if updated else "修改公海/划转规则（无变更项）",
               before=before_snap, after=after_map)
    db.commit()
    return ok({"updated": updated}, "规则已更新")


# ============================ 自动编号 ============================
@router.get("/code-sequences", response_model=dict)
async def list_code_sequences(db: Session = Depends(get_db), uid: int = Depends(get_uid)):
    prefixes = db.query(DictItem).filter(
        DictItem.dict_type == 'code_prefix', DictItem.is_deleted == 0
    ).order_by(DictItem.id).all()
    period = datetime.now().strftime('%Y%m%d')
    seqs = {s.seq_key: s for s in db.query(CodeSequence).filter(CodeSequence.period_key == period).all()}
    items = []
    for p in prefixes:
        s = seqs.get(p.code)
        items.append({
            "id": p.id, "key": p.code, "prefix": p.label, "period": period,
            "current_value": s.current_value if s else 0,
            "preview": f"{p.label}{period}-{(s.current_value + 1 if s else 1):03d}",
        })
    return ok(items)


@router.put("/code-sequences/{dict_id}", response_model=dict)
async def update_code_prefix(dict_id: int, data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    obj = db.query(DictItem).filter(DictItem.id == dict_id, DictItem.dict_type == 'code_prefix',
                                    DictItem.is_deleted == 0).first()
    if not obj:
        raise HTTPException(404, "编号规则不存在")
    if not data.get('prefix'):
        raise HTTPException(400, "前缀不能为空")
    before_label = obj.label
    obj.label = str(data['prefix']).strip()[:20]
    log_change(db, me.id, 'basedata', 'UPDATE',
               f"修改编号规则前缀：{obj.code}（ID {obj.id}）",
               before={'prefix': before_label}, after={'prefix': obj.label}, labels={'prefix': '编号前缀'})
    db.commit()
    return ok(to_dict(obj), "更新成功")
