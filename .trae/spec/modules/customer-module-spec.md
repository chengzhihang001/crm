# 模块Spec：客户管理模块

> 所属项目：法律服务 CRM 系统
> 文档版本：v1.0.0
> 创建日期：2026-04-11
> 状态：已冻结（Frozen）
> 与整体Spec一致性：✅ 已校验

---

## 1. 模块概述

### 1.1 模块定位
客户管理模块是CRM系统的核心模块，负责客户信息的录入、维护、分级、标签化管理，以及跟进记录的管理。该模块为销售团队提供完整的客户管理工具，支持客户全生命周期管理。

### 1.2 业务目标
- 建立完整的客户信息档案
- 实现客户分级和标签化管理
- 支持客户跟进记录管理
- 提供客户数据分析和报表
- 支持客户公海池管理

### 1.3 使用角色
| 角色 | 权限 | 操作范围 |
|------|------|----------|
| 销售经理 | 全部权限 | 全部客户 |
| 销售专员 | 查看、编辑、跟进 | 自己负责的客户 |
| 服务经理 | 查看权限 | 全部客户 |
| 系统管理员 | 全部权限 | 全部客户 |

---

## 2. 功能需求

### 2.1 功能清单

| 功能ID | 功能名称 | 优先级 | 复杂度 | 状态 |
|--------|----------|--------|--------|------|
| CM-001 | 客户列表查询 | P0 | 中 | 待开发 |
| CM-002 | 客户详情查看 | P0 | 低 | 待开发 |
| CM-003 | 客户创建 | P0 | 中 | 待开发 |
| CM-004 | 客户编辑 | P0 | 中 | 待开发 |
| CM-005 | 客户删除 | P0 | 低 | 待开发 |
| CM-006 | 客户批量删除 | P1 | 中 | 待开发 |
| CM-007 | 客户导出 | P1 | 中 | 待开发 |
| CM-008 | 客户导入 | P1 | 高 | 待开发 |
| CM-009 | 客户转移 | P1 | 中 | 待开发 |
| CM-010 | 客户分配 | P1 | 中 | 待开发 |
| CM-011 | 客户标签管理 | P1 | 中 | 待开发 |
| CM-012 | 跟进记录管理 | P0 | 中 | 待开发 |
| CM-013 | 公海池管理 | P1 | 高 | 待开发 |
| CM-014 | 客户统计报表 | P2 | 中 | 待开发 |

### 2.2 功能详细说明

#### CM-001 客户列表查询
**功能描述**：支持多条件筛选和分页查询客户列表

**输入**：
- 关键词（客户名称、联系人、手机号）
- 客户类型（企业/个人）
- 客户等级（A/B/C）
- 客户状态（潜在客户/跟进中/合作中/已流失）
- 客户来源（线上/线下/转介绍/其他）
- 负责人
- 创建时间范围
- 分页参数（page, page_size）

**输出**：
- 客户列表（包含基本信息、标签、负责人）
- 分页信息（total, page, page_size, total_pages）

**业务规则**：
- 销售专员只能查看自己负责的客户
- 销售经理可以查看全部客户
- 支持手机号脱敏显示
- 支持按创建时间倒序排列

#### CM-003 客户创建
**功能描述**：创建新客户信息

**输入**：
- 客户名称（必填）
- 联系人姓名（必填）
- 联系人手机（必填，唯一校验）
- 联系人邮箱（选填）
- 地址（选填）
- 客户类型（必填：企业/个人）
- 客户等级（必填：A/B/C，默认C）
- 客户来源（选填）
- 所属行业（选填）
- 企业规模（选填）
- 备注（选填）

**输出**：
- 客户ID
- 客户编号（自动生成）
- 创建时间

**业务规则**：
- 客户编号格式：C + 年份 + 5位序号（如C202400001）
- 手机号格式校验
- 邮箱格式校验
- 创建人自动设为当前用户
- 负责人默认设为创建人

#### CM-012 跟进记录管理
**功能描述**：管理客户跟进记录

**输入**：
- 跟进类型（电话/拜访/邮件/微信/其他）
- 跟进内容（必填）
- 跟进结果（有意向/考虑中/拒绝/其他）
- 下次跟进时间（选填）
- 下次跟进计划（选填）
- 附件（选填）

**输出**：
- 跟进记录ID
- 创建时间

**业务规则**：
- 创建跟进记录后更新客户最后跟进时间
- 下次跟进时间需大于当前时间
- 支持附件上传（图片、文档）

---

## 3. 数据模型

### 3.1 实体关系

```
Customer（客户）
├── 1:N FollowRecord（跟进记录）
├── 1:N CustomerFile（客户资料）
├── N:M CustomerTag（客户标签）
├── 1:N Service（服务）
├── 1:N SalesOpportunity（销售机会）
└── 1:1 User（负责人）
```

### 3.2 数据字典

#### 客户表（customers）
详见 [db-schema.md](./db-schema.md) 第2.2.1节

#### 客户标签表（customer_tags）
详见 [db-schema.md](./db-schema.md) 第2.2.2节

#### 跟进记录表（follow_records）
详见 [db-schema.md](./db-schema.md) 第2.2.4节

---

## 4. 接口规范

### 4.1 接口清单

| 接口ID | 接口名称 | 方法 | 路径 | 权限 |
|--------|----------|------|------|------|
| CM-API-001 | 获取客户列表 | GET | /customers | customer:view |
| CM-API-002 | 获取客户详情 | GET | /customers/{id} | customer:view |
| CM-API-003 | 创建客户 | POST | /customers | customer:create |
| CM-API-004 | 更新客户 | PUT | /customers/{id} | customer:update |
| CM-API-005 | 删除客户 | DELETE | /customers/{id} | customer:delete |
| CM-API-006 | 批量删除客户 | POST | /customers/batch-delete | customer:delete |
| CM-API-007 | 导出客户 | GET | /customers/export | customer:export |
| CM-API-008 | 导入客户 | POST | /customers/import | customer:create |
| CM-API-009 | 转移客户 | PUT | /customers/{id}/transfer | customer:update |
| CM-API-010 | 分配客户 | PUT | /customers/{id}/assign | customer:update |
| CM-API-011 | 领取客户 | POST | /customers/{id}/claim | customer:update |
| CM-API-012 | 退回公海池 | PUT | /customers/{id}/return-to-pool | customer:update |
| CM-API-013 | 获取跟进记录 | GET | /customers/{id}/follow-records | customer:view |
| CM-API-014 | 创建跟进记录 | POST | /customers/{id}/follow-records | customer:update |
| CM-API-015 | 获取客户标签 | GET | /customers/{id}/tags | customer:view |
| CM-API-016 | 更新客户标签 | PUT | /customers/{id}/tags | customer:update |

### 4.2 接口详细说明

#### CM-API-001 获取客户列表
```
GET /api/v1/customers?page=1&page_size=20&keyword=张三&type=enterprise&level=A
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "items": [
      {
        "id": 1,
        "customer_no": "C20240001",
        "name": "张三律师事务所",
        "contact_name": "张三",
        "contact_phone": "138****8000",
        "type": "enterprise",
        "level": "A",
        "status": "following",
        "owner": {"id": 2, "real_name": "李四"},
        "tags": [{"id": 1, "name": "VIP客户", "color": "#f5222d"}],
        "last_follow_at": "2026-04-10 15:30:00",
        "created_at": "2026-04-01 09:00:00"
      }
    ],
    "total": 100,
    "page": 1,
    "page_size": 20,
    "total_pages": 5
  }
}
```

#### CM-API-003 创建客户
```
POST /api/v1/customers
Authorization: Bearer {token}
Content-Type: application/json

Request:
{
  "name": "张三律师事务所",
  "contact_name": "张三",
  "contact_phone": "13800138000",
  "contact_email": "zhangsan@example.com",
  "address": "北京市朝阳区xxx路xxx号",
  "type": "enterprise",
  "level": "A",
  "source": "online",
  "industry": "法律服务",
  "remark": "重要客户"
}

Response:
{
  "code": 200,
  "message": "创建成功",
  "data": {
    "id": 1,
    "customer_no": "C20240001",
    "name": "张三律师事务所",
    "created_at": "2026-04-11 10:00:00"
  }
}
```

---

## 5. 页面设计

### 5.1 页面清单

| 页面ID | 页面名称 | 路由 | 权限 |
|--------|----------|------|------|
| CM-PAGE-001 | 客户列表页 | /customer/list | customer:view |
| CM-PAGE-002 | 客户详情页 | /customer/detail/:id | customer:view |
| CM-PAGE-003 | 客户创建页 | /customer/create | customer:create |
| CM-PAGE-004 | 客户编辑页 | /customer/edit/:id | customer:update |
| CM-PAGE-005 | 公海池页 | /customer/pool | customer:view |

### 5.2 页面原型

#### CM-PAGE-001 客户列表页
**布局**：
- 顶部：搜索栏 + 筛选器 + 操作按钮
- 中部：客户表格（支持分页、排序）
- 底部：分页组件

**功能**：
- 关键词搜索
- 多条件筛选
- 批量操作（删除、导出、转移）
- 表格排序
- 分页浏览

**参考截图**：
- 参考现有CRM系统客户列表页面
- 表格列：客户编号、客户名称、联系人、手机、类型、等级、状态、负责人、最后跟进时间、操作

---

## 6. 业务规则

### 6.1 客户编号生成规则
- 格式：C + 年份 + 5位序号
- 示例：C202400001
- 生成方式：数据库自增或程序生成

### 6.2 客户等级规则
- A级：重要客户，年合同额>50万
- B级：一般客户，年合同额10-50万
- C级：潜在客户，年合同额<10万

### 6.3 公海池规则
- 自动回收：15天未跟进自动回收
- 手动回收：销售人员可主动退回
- 领取限制：每人最多持有50个客户
- 保护期：新分配客户3天内不可回收

### 6.4 数据权限规则
- 销售专员：只能查看自己负责的客户
- 销售经理：可以查看全部客户
- 服务经理：可以查看全部客户（只读）
- 系统管理员：全部权限

---

## 7. 非功能需求

### 7.1 性能需求
- 客户列表查询：< 500ms
- 客户详情加载：< 300ms
- 支持并发100用户

### 7.2 安全需求
- 手机号脱敏显示
- 敏感操作需二次确认
- 删除操作需审批
- 操作日志记录

### 7.3 可用性需求
- 支持Excel导入导出
- 支持批量操作
- 表单验证友好提示

---

## 8. 验收标准

### 8.1 功能验收
- [ ] 客户CRUD功能完整
- [ ] 客户标签功能完整
- [ ] 跟进记录功能完整
- [ ] 公海池功能完整
- [ ] 导入导出功能完整

### 8.2 性能验收
- [ ] 列表查询<500ms
- [ ] 并发100用户稳定

### 8.3 安全验收
- [ ] 数据权限控制正确
- [ ] 敏感操作有日志

---

## 9. 与整体Spec的一致性

### 9.1 术语一致性
| 术语 | 本模块使用 | 整体Spec | 一致性 |
|------|------------|----------|--------|
| 客户 | Customer | Customer | ✅ |
| 跟进记录 | FollowRecord | FollowRecord | ✅ |
| 客户标签 | CustomerTag | CustomerTag | ✅ |
| 公海池 | CustomerPool | CustomerPool | ✅ |

### 9.2 接口一致性
- 接口URL规范符合整体Spec
- 请求响应格式符合整体Spec
- 错误码定义符合整体Spec

### 9.3 数据模型一致性
- 表名、字段名符合整体Spec
- 数据类型、约束符合整体Spec
- 索引设计符合整体Spec

---

## 10. 附录

### 10.1 参考文档
- [spec.md](../spec.md)
- [architecture.md](../architecture.md)
- [db-schema.md](../db-schema.md)
- [api-spec.md](../api-spec.md)

### 10.2 变更记录
| 版本 | 日期 | 变更内容 | 变更人 |
|------|------|----------|--------|
| v1.0.0 | 2026-04-11 | 初始版本 | - |

---

**本文档已冻结，任何变更需经过变更控制流程。**