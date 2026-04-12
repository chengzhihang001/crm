# 法律服务 CRM 系统 - 接口规范文档

> 文档版本：v1.0.0
> 创建日期：2026-04-11
> 状态：已冻结（Frozen）
> 协议：RESTful API + JSON

---

## 1. 接口概述

### 1.1 基础信息
- **基础URL**：`http://localhost:8000/api/v1`
- **协议**：HTTPS（生产环境）
- **数据格式**：JSON
- **字符编码**：UTF-8
- **认证方式**：Bearer Token（JWT）

### 1.2 请求规范
- **Content-Type**：`application/json`
- **Authorization**：`Bearer {access_token}`
- **时区**：UTC+8（Asia/Shanghai）
- **日期格式**：`YYYY-MM-DD`
- **时间格式**：`YYYY-MM-DD HH:mm:ss`

### 1.3 响应规范

#### 成功响应
```json
{
  "code": 200,
  "message": "操作成功",
  "data": {},
  "timestamp": 1712812800
}
```

#### 分页响应
```json
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "items": [],
    "total": 100,
    "page": 1,
    "page_size": 20,
    "total_pages": 5
  }
}
```

#### 错误响应
```json
{
  "code": 400,
  "message": "请求参数错误",
  "data": null,
  "timestamp": 1712812800
}
```

---

## 2. 错误码定义

| 错误码 | 含义 | HTTP状态码 | 说明 |
|--------|------|------------|------|
| 200 | 成功 | 200 | 操作成功完成 |
| 400 | 请求参数错误 | 400 | 参数校验失败 |
| 401 | 未授权 | 401 | Token无效或过期 |
| 403 | 禁止访问 | 403 | 权限不足 |
| 404 | 资源不存在 | 404 | 请求的资源不存在 |
| 409 | 资源冲突 | 409 | 数据冲突（如重复） |
| 422 | 业务逻辑错误 | 422 | 业务规则校验失败 |
| 429 | 请求过于频繁 | 429 | 触发限流 |
| 500 | 服务器内部错误 | 500 | 系统异常 |

---

## 3. 接口清单

### 3.1 认证模块（Auth）

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 登录 | POST | /auth/login | 用户登录 | 公开 |
| 登出 | POST | /auth/logout | 用户登出 | 需登录 |
| 刷新Token | POST | /auth/refresh | 刷新Access Token | 需登录 |
| 修改密码 | PUT | /auth/password | 修改密码 | 需登录 |
| 获取当前用户 | GET | /auth/me | 获取当前登录用户信息 | 需登录 |

#### 登录接口
```
POST /auth/login
Content-Type: application/json

Request:
{
  "username": "admin",
  "password": "admin123"
}

Response:
{
  "code": 200,
  "message": "登录成功",
  "data": {
    "access_token": "eyJhbGciOiJIUzI1NiIs...",
    "refresh_token": "eyJhbGciOiJIUzI1NiIs...",
    "token_type": "bearer",
    "expires_in": 900
  }
}
```

---

### 3.2 用户管理模块（Users）

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取用户列表 | GET | /users | 分页查询用户 | user:view |
| 获取用户详情 | GET | /users/{id} | 获取指定用户 | user:view |
| 创建用户 | POST | /users | 创建新用户 | user:create |
| 更新用户 | PUT | /users/{id} | 更新用户信息 | user:update |
| 删除用户 | DELETE | /users/{id} | 删除用户 | user:delete |
| 重置密码 | PUT | /users/{id}/reset-password | 重置用户密码 | user:update |
| 更新用户状态 | PUT | /users/{id}/status | 启用/禁用用户 | user:update |

#### 获取用户列表
```
GET /users?page=1&page_size=20&keyword=admin&status=1
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "items": [
      {
        "id": 1,
        "username": "admin",
        "email": "admin@legalcrm.com",
        "phone": "13800138000",
        "real_name": "系统管理员",
        "department": "技术部",
        "position": "管理员",
        "status": 1,
        "is_superuser": 1,
        "last_login_at": "2026-04-11 10:00:00",
        "created_at": "2026-04-01 00:00:00"
      }
    ],
    "total": 1,
    "page": 1,
    "page_size": 20,
    "total_pages": 1
  }
}
```

---

### 3.3 客户管理模块（Customers）

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取客户列表 | GET | /customers | 分页查询客户 | customer:view |
| 获取客户详情 | GET | /customers/{id} | 获取客户详情 | customer:view |
| 创建客户 | POST | /customers | 创建新客户 | customer:create |
| 更新客户 | PUT | /customers/{id} | 更新客户信息 | customer:update |
| 删除客户 | DELETE | /customers/{id} | 删除客户 | customer:delete |
| 批量删除 | POST | /customers/batch-delete | 批量删除客户 | customer:delete |
| 导出客户 | GET | /customers/export | 导出客户数据 | customer:export |
| 导入客户 | POST | /customers/import | 导入客户数据 | customer:create |
| 转移客户 | PUT | /customers/{id}/transfer | 转移客户负责人 | customer:update |
| 分配客户 | PUT | /customers/{id}/assign | 分配客户给销售 | customer:update |
| 领取客户 | POST | /customers/{id}/claim | 从公海池领取客户 | customer:update |
| 退回公海池 | PUT | /customers/{id}/return-to-pool | 退回公海池 | customer:update |
| 获取跟进记录 | GET | /customers/{id}/follow-records | 获取客户跟进记录 | customer:view |
| 创建跟进记录 | POST | /customers/{id}/follow-records | 创建跟进记录 | customer:update |
| 获取客户标签 | GET | /customers/{id}/tags | 获取客户标签 | customer:view |
| 更新客户标签 | PUT | /customers/{id}/tags | 更新客户标签 | customer:update |

#### 获取客户列表
```
GET /customers?page=1&page_size=20&keyword=张三&type=enterprise&level=A&status=following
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
        "contact_email": "zhangsan@example.com",
        "type": "enterprise",
        "level": "A",
        "status": "following",
        "source": "online",
        "owner": {
          "id": 2,
          "real_name": "李四"
        },
        "tags": [
          {"id": 1, "name": "VIP客户", "color": "#f5222d"}
        ],
        "last_follow_at": "2026-04-10 15:30:00",
        "next_follow_at": "2026-04-12 10:00:00",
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

#### 创建客户
```
POST /customers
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
  "remark": "重要客户，需重点跟进"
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

### 3.4 服务管理模块（Services）

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取服务列表 | GET | /services | 分页查询服务 | service:view |
| 获取服务详情 | GET | /services/{id} | 获取服务详情 | service:view |
| 获取服务进度 | GET | /services/{id}/progress | 获取完整服务进度（方案C） | service:view |
| 刷新服务缓存 | POST | /services/{id}/refresh-cache | 刷新服务进度缓存 | service:update |
| 创建服务 | POST | /services | 创建新服务 | service:create |
| 更新服务 | PUT | /services/{id} | 更新服务信息 | service:update |
| 删除服务 | DELETE | /services/{id} | 删除服务 | service:delete |
| 更新服务进度 | PUT | /services/{id}/progress | 更新服务进度 | service:update |
| 获取服务节点 | GET | /services/{id}/stages | 获取服务节点列表 | service:view |
| 更新节点状态 | PUT | /services/{id}/stages/{stage_id} | 更新节点状态 | service:update |
| 获取动态字段 | GET | /services/{id}/dynamic-fields | 获取服务动态字段值 | service:view |
| 更新动态字段 | PUT | /services/{id}/dynamic-fields | 更新服务动态字段值 | service:update |
| 获取服务模板 | GET | /service-templates | 获取服务模板列表 | service:view |
| 创建服务模板 | POST | /service-templates | 创建服务模板 | service:create |

#### 获取服务进度（方案C：混合缓存方案）
```
GET /api/v1/services/{id}/progress
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "service_id": 1,
    "service_no": "S20240001",
    "service_name": "合同起草服务",
    "status": "processing",
    "overall_progress": 60,
    "cost": 5000.00,
    "paid_amount": 3000.00,
    "customer": {
      "id": 1,
      "name": "张三律师事务所",
      "contact_name": "张三",
      "contact_phone": "138****8000",
      "level": "A"
    },
    "contract": {
      "id": 1,
      "contract_no": "C20240001",
      "amount": 5000.00,
      "start_date": "2026-04-15",
      "end_date": "2026-04-30"
    },
    "current_stage": {
      "name": "合同起草",
      "status": "processing",
      "completed_at": null
    },
    "stages": [
      {"name": "需求确认", "status": "completed", "completed_at": "2026-04-15 10:00:00"},
      {"name": "合同起草", "status": "processing", "completed_at": null},
      {"name": "客户确认", "status": "pending", "completed_at": null},
      {"name": "合同定稿", "status": "pending", "completed_at": null},
      {"name": "交付归档", "status": "pending", "completed_at": null}
    ],
    "dynamic_values": {
      "filing_status": "unfiled",
      "filing_court": null,
      "filing_date": null,
      "claim_amount": 100000.00,
      "recovered_amount": null,
      "recovery_rate": null,
      "service_method": "onsite"
    },
    "statistics": {
      "total_stages": 5,
      "completed_stages": 1,
      "remaining_stages": 4
    },
    "owner": {
      "id": 2,
      "real_name": "李四"
    },
    "cache_info": {
      "cached": true,
      "cached_at": "2026-04-11 10:00:00",
      "expires_at": "2026-04-11 11:00:00"
    }
  }
}
```

#### 刷新服务缓存
```
POST /api/v1/services/{id}/refresh-cache
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "缓存刷新成功",
  "data": {
    "service_id": 1,
    "refreshed_at": "2026-04-11 10:05:00"
  }
}
```

#### 获取动态字段值
```
GET /api/v1/services/{id}/dynamic-fields
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "service_id": 1,
    "fields": [
      {
        "field_code": "filing_status",
        "field_name": "立案情况",
        "field_type": "select",
        "value": "unfiled",
        "options": [
          {"label": "已立案", "value": "filed"},
          {"label": "未立案", "value": "unfiled"},
          {"label": "立案中", "value": "filing"}
        ]
      },
      {
        "field_code": "claim_amount",
        "field_name": "诉讼标的金额",
        "field_type": "number",
        "value": 100000.00
      }
    ]
  }
}
```

#### 更新动态字段值
```
PUT /api/v1/services/{id}/dynamic-fields
Authorization: Bearer {token}
Content-Type: application/json

Request:
{
  "fields": {
    "filing_status": "filed",
    "filing_court": "北京市朝阳区人民法院",
    "filing_date": "2026-04-20",
    "claim_amount": 100000.00
  }
}

Response:
{
  "code": 200,
  "message": "更新成功",
  "data": {
    "service_id": 1,
    "updated_fields": ["filing_status", "filing_court", "filing_date", "claim_amount"],
    "updated_at": "2026-04-11 10:10:00"
  }
}
```

---

### 3.5 收款管理模块（Payments）【新增】

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取收款列表 | GET | /payments | 分页查询收款记录 | payment:view |
| 获取收款详情 | GET | /payments/{id} | 获取收款详情 | payment:view |
| 创建收款记录 | POST | /payments | 创建收款记录 | payment:create |
| 更新收款记录 | PUT | /payments/{id} | 更新收款记录 | payment:update |
| 删除收款记录 | DELETE | /payments/{id} | 删除收款记录（仅草稿） | payment:delete |
| 核对收款 | POST | /payments/{id}/reconcile | 核对收款 | payment:reconcile |
| 取消核对 | POST | /payments/{id}/unreconcile | 取消核对 | payment:reconcile |
| 获取收款统计 | GET | /payments/statistics | 获取收款统计 | payment:view |
| 导出收款记录 | GET | /payments/export | 导出收款记录 | payment:export |
| 获取合同收款计划 | GET | /contracts/{id}/payment-plans | 获取合同收款计划 | payment:view |
| 创建收款计划 | POST | /contracts/{id}/payment-plans | 创建收款计划 | payment:create |
| 更新收款计划 | PUT | /contracts/{id}/payment-plans/{plan_id} | 更新收款计划 | payment:update |
| 获取收款提醒 | GET | /payment-reminders | 获取收款提醒列表 | payment:view |
| 发送收款提醒 | POST | /payment-reminders/{id}/send | 发送收款提醒 | payment:remind |

#### 获取收款列表
```
GET /api/v1/payments?page=1&page_size=20&start_date=2026-01-01&end_date=2026-12-31&customer_id=1&payment_type=deposit&reconciliation_status=pending
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "items": [
      {
        "id": 1,
        "payment_no": "P20240001",
        "payment_date": "2026-04-15",
        "payment_type": "deposit",
        "payment_type_name": "定金",
        "amount": 10000.00,
        "currency": "CNY",
        "customer": {
          "id": 1,
          "name": "张三律师事务所"
        },
        "contract": {
          "id": 1,
          "contract_no": "C20240001",
          "name": "合同起草服务"
        },
        "payment_method": "bank_transfer",
        "transaction_no": "2026041512345678",
        "reconciliation_status": "confirmed",
        "reconciled_at": "2026-04-15 10:30:00",
        "invoice_no": "INV20240001",
        "attachments": [
          {"name": "银行回单.pdf", "url": "/uploads/..."}
        ],
        "remark": "合同定金",
        "created_at": "2026-04-15 10:00:00"
      }
    ],
    "total": 100,
    "statistics": {
      "total_amount": 500000.00,
      "confirmed_amount": 450000.00,
      "pending_amount": 50000.00
    }
  }
}
```

#### 创建收款记录
```
POST /api/v1/payments
Authorization: Bearer {token}
Content-Type: application/json

Request:
{
  "contract_id": 1,
  "customer_id": 1,
  "payment_date": "2026-04-15",
  "payment_type": "deposit",
  "amount": 10000.00,
  "payment_method": "bank_transfer",
  "transaction_no": "2026041512345678",
  "bank_account": "中国银行1234567890",
  "payer_name": "张三律师事务所",
  "invoice_no": "INV20240001",
  "remark": "合同定金"
}

Response:
{
  "code": 200,
  "message": "创建成功",
  "data": {
    "id": 1,
    "payment_no": "P20240001",
    "created_at": "2026-04-15 10:00:00"
  }
}
```

#### 核对收款
```
POST /api/v1/payments/{id}/reconcile
Authorization: Bearer {token}
Content-Type: application/json

Request:
{
  "reconciliation_remark": "与银行流水核对一致"
}

Response:
{
  "code": 200,
  "message": "核对成功",
  "data": {
    "id": 1,
    "reconciliation_status": "confirmed",
    "reconciled_at": "2026-04-15 10:30:00",
    "reconciled_by": {
      "id": 1,
      "real_name": "财务专员"
    }
  }
}
```

#### 获取合同收款计划
```
GET /api/v1/contracts/{id}/payment-plans
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "contract_id": 1,
    "contract_amount": 50000.00,
    "plans": [
      {
        "id": 1,
        "stage_name": "签约时",
        "stage_order": 1,
        "payment_type": "deposit",
        "payment_type_name": "定金",
        "trigger_condition": "合同签署后3日内",
        "planned_amount": 15000.00,
        "planned_date": "2026-04-18",
        "actual_amount": 15000.00,
        "actual_date": "2026-04-15",
        "status": "paid",
        "actual_payment": {
          "id": 1,
          "payment_no": "P20240001"
        }
      },
      {
        "id": 2,
        "stage_name": "服务完成50%",
        "stage_order": 2,
        "payment_type": "progress",
        "payment_type_name": "进度款",
        "trigger_condition": "服务完成50%",
        "planned_amount": 20000.00,
        "planned_date": "2026-04-25",
        "status": "pending"
      },
      {
        "id": 3,
        "stage_name": "项目完成",
        "stage_order": 3,
        "payment_type": "final",
        "payment_type_name": "尾款",
        "trigger_condition": "项目验收完成",
        "planned_amount": 15000.00,
        "planned_date": "2026-04-30",
        "status": "pending"
      }
    ],
    "statistics": {
      "total_planned": 50000.00,
      "total_received": 15000.00,
      "total_pending": 35000.00,
      "progress": "30%"
    }
  }
}
```

#### 获取收款提醒
```
GET /api/v1/payment-reminders?status=pending&type=overdue
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "items": [
      {
        "id": 1,
        "contract": {
          "id": 1,
          "contract_no": "C20240001",
          "name": "合同起草服务"
        },
        "customer": {
          "id": 1,
          "name": "张三律师事务所",
          "contact_name": "张三",
          "contact_phone": "13800138000"
        },
        "reminder_type": "overdue",
        "planned_date": "2026-04-25",
        "reminder_date": "2026-04-26",
        "amount": 20000.00,
        "days_overdue": 1,
        "status": "pending",
        "notification_method": "system",
        "notification_content": "您有一笔20000.00元的进度款已逾期1天，请及时跟进。"
      }
    ],
    "total": 5,
    "summary": {
      "overdue_count": 3,
      "overdue_amount": 55000.00,
      "before_due_count": 2,
      "before_due_amount": 30000.00
    }
  }
}
```

---

### 3.6 销售机会模块（Opportunities）
```
POST /services
Authorization: Bearer {token}
Content-Type: application/json

Request:
{
  "customer_id": 1,
  "name": "合同起草服务",
  "type": "legal",
  "template_id": 2,
  "cost": 5000.00,
  "start_date": "2026-04-15",
  "end_date": "2026-04-30",
  "description": "为客户起草劳动合同"
}

Response:
{
  "code": 200,
  "message": "创建成功",
  "data": {
    "id": 1,
    "service_no": "S20240001",
    "name": "合同起草服务",
    "status": "pending",
    "progress": 0,
    "created_at": "2026-04-11 10:00:00"
  }
}
```

---

### 3.5 销售机会模块（Opportunities）

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取机会列表 | GET | /opportunities | 分页查询机会 | opportunity:view |
| 获取机会详情 | GET | /opportunities/{id} | 获取机会详情 | opportunity:view |
| 创建机会 | POST | /opportunities | 创建新机会 | opportunity:create |
| 更新机会 | PUT | /opportunities/{id} | 更新机会信息 | opportunity:update |
| 删除机会 | DELETE | /opportunities/{id} | 删除机会 | opportunity:delete |
| 更新机会阶段 | PUT | /opportunities/{id}/stage | 更新销售阶段 | opportunity:update |
| 获取销售漏斗 | GET | /opportunities/funnel | 获取销售漏斗数据 | opportunity:view |
| 获取业绩统计 | GET | /opportunities/statistics | 获取业绩统计 | opportunity:view |

#### 获取销售漏斗
```
GET /opportunities/funnel?start_date=2026-01-01&end_date=2026-12-31
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "funnel": [
      {"stage": "lead", "name": "线索", "count": 100, "amount": 500000},
      {"stage": "qualified", "name": "资质审核", "count": 60, "amount": 300000},
      {"stage": "proposal", "name": "方案报价", "count": 40, "amount": 200000},
      {"stage": "negotiation", "name": "谈判", "count": 20, "amount": 100000},
      {"stage": "closed_won", "name": "成交", "count": 10, "amount": 50000}
    ],
    "conversion_rates": {
      "lead_to_qualified": "60%",
      "qualified_to_proposal": "67%",
      "proposal_to_negotiation": "50%",
      "negotiation_to_closed": "50%"
    }
  }
}
```

---

### 3.6 报表统计模块（Reports）

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 客户统计 | GET | /reports/customers | 客户数据统计 | report:view |
| 服务统计 | GET | /reports/services | 服务数据统计 | report:view |
| 销售统计 | GET | /reports/sales | 销售数据统计 | report:view |
| 满意度统计 | GET | /reports/satisfaction | 满意度统计 | report:view |
| Dashboard数据 | GET | /reports/dashboard | Dashboard首页数据 | report:view |

#### Dashboard数据
```
GET /reports/dashboard
Authorization: Bearer {token}

Response:
{
  "code": 200,
  "message": "查询成功",
  "data": {
    "statistics": {
      "total_customers": 1000,
      "new_customers_today": 5,
      "new_customers_month": 50,
      "total_services": 500,
      "processing_services": 100,
      "completed_services_month": 80,
      "total_opportunities": 200,
      "opportunities_amount": 1000000,
      "closed_amount_month": 200000,
      "satisfaction_score": 4.5
    },
    "trends": {
      "customer_trend": [
        {"date": "2026-04-01", "count": 10},
        {"date": "2026-04-02", "count": 15}
      ],
      "service_trend": [
        {"date": "2026-04-01", "count": 5},
        {"date": "2026-04-02", "count": 8}
      ]
    },
    "distribution": {
      "customer_level": [
        {"level": "A", "count": 100},
        {"level": "B", "count": 300},
        {"level": "C", "count": 600}
      ],
      "customer_status": [
        {"status": "potential", "count": 400},
        {"status": "following", "count": 300},
        {"status": "cooperating", "count": 250},
        {"status": "lost", "count": 50}
      ]
    }
  }
}
```

---

### 3.7 系统管理模块（System）

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取角色列表 | GET | /roles | 获取角色列表 | role:view |
| 创建角色 | POST | /roles | 创建角色 | role:create |
| 更新角色 | PUT | /roles/{id} | 更新角色 | role:update |
| 删除角色 | DELETE | /roles/{id} | 删除角色 | role:delete |
| 获取权限树 | GET | /permissions/tree | 获取权限树 | permission:view |
| 获取系统配置 | GET | /configs | 获取系统配置 | config:view |
| 更新系统配置 | PUT | /configs/{key} | 更新系统配置 | config:update |
| 获取操作日志 | GET | /logs | 获取操作日志 | log:view |
| 导出操作日志 | GET | /logs/export | 导出操作日志 | log:export |

---

## 4. 预留扩展接口（P3功能）

> 以下接口为**远期扩展功能预留**，当前版本仅定义接口规范，不实现相关功能。
> 预留功能：进度通知模板化配置

### 4.1 通知模板管理接口【预留】

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取模板列表 | GET | /notification-templates | 获取通知模板列表 | notification:template:view |
| 获取模板详情 | GET | /notification-templates/{id} | 获取模板详情 | notification:template:view |
| 创建模板 | POST | /notification-templates | 创建通知模板 | notification:template:create |
| 更新模板 | PUT | /notification-templates/{id} | 更新通知模板 | notification:template:update |
| 删除模板 | DELETE | /notification-templates/{id} | 删除通知模板 | notification:template:delete |
| 预览模板 | POST | /notification-templates/{id}/preview | 预览模板渲染效果 | notification:template:view |

**说明：**
- **状态：预留，当前不实现**
- 用于远期扩展进度通知模板管理功能
- 支持自定义通知模板和变量配置

---

### 4.2 通知规则管理接口【预留】

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取规则列表 | GET | /notification-rules | 获取通知规则列表 | notification:rule:view |
| 获取规则详情 | GET | /notification-rules/{id} | 获取规则详情 | notification:rule:view |
| 创建规则 | POST | /notification-rules | 创建通知规则 | notification:rule:create |
| 更新规则 | PUT | /notification-rules/{id} | 更新通知规则 | notification:rule:update |
| 删除规则 | DELETE | /notification-rules/{id} | 删除通知规则 | notification:rule:delete |
| 启用/禁用规则 | PUT | /notification-rules/{id}/status | 启用或禁用规则 | notification:rule:update |

**说明：**
- **状态：预留，当前不实现**
- 用于配置通知触发规则和接收人

---

### 4.3 通知记录查询接口【预留】

| 接口 | 方法 | 路径 | 说明 | 权限 |
|------|------|------|------|------|
| 获取通知记录 | GET | /notification-logs | 获取通知发送记录 | notification:log:view |
| 获取通知详情 | GET | /notification-logs/{id} | 获取通知详情 | notification:log:view |
| 重发通知 | POST | /notification-logs/{id}/resend | 重发失败的通知 | notification:send |
| 获取通知统计 | GET | /notification-logs/statistics | 获取通知发送统计 | notification:log:view |

**说明：**
- **状态：预留，当前不实现**
- 用于查询通知发送历史和统计

---

## 5. 数据模型

### 4.1 用户模型（User）
```json
{
  "id": 1,
  "username": "admin",
  "email": "admin@legalcrm.com",
  "phone": "13800138000",
  "real_name": "系统管理员",
  "department": "技术部",
  "position": "管理员",
  "avatar": "https://example.com/avatar.jpg",
  "status": 1,
  "is_superuser": 1,
  "roles": [
    {"id": 1, "name": "超级管理员", "code": "super_admin"}
  ],
  "permissions": ["user:view", "user:create", "user:update"],
  "last_login_at": "2026-04-11 10:00:00",
  "created_at": "2026-04-01 00:00:00"
}
```

### 4.2 客户模型（Customer）
```json
{
  "id": 1,
  "customer_no": "C20240001",
  "name": "张三律师事务所",
  "contact_name": "张三",
  "contact_phone": "13800138000",
  "contact_email": "zhangsan@example.com",
  "address": "北京市朝阳区xxx路xxx号",
  "type": "enterprise",
  "level": "A",
  "status": "following",
  "source": "online",
  "industry": "法律服务",
  "scale": "50-100人",
  "owner": {
    "id": 2,
    "real_name": "李四"
  },
  "tags": [
    {"id": 1, "name": "VIP客户", "color": "#f5222d"}
  ],
  "is_in_pool": 0,
  "last_follow_at": "2026-04-10 15:30:00",
  "next_follow_at": "2026-04-12 10:00:00",
  "remark": "重要客户",
  "created_at": "2026-04-01 09:00:00"
}
```

---

## 5. 附录

### 5.1 接口调用示例

#### Python示例
```python
import requests

# 登录
response = requests.post('http://localhost:8000/api/v1/auth/login', json={
    'username': 'admin',
    'password': 'admin123'
})
token = response.json()['data']['access_token']

# 获取客户列表
headers = {'Authorization': f'Bearer {token}'}
response = requests.get('http://localhost:8000/api/v1/customers', headers=headers)
customers = response.json()['data']['items']
```

#### JavaScript示例
```javascript
// 登录
const login = async () => {
  const response = await fetch('http://localhost:8000/api/v1/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: 'admin', password: 'admin123' })
  });
  const data = await response.json();
  localStorage.setItem('token', data.data.access_token);
};

// 获取客户列表
const getCustomers = async () => {
  const token = localStorage.getItem('token');
  const response = await fetch('http://localhost:8000/api/v1/customers', {
    headers: { 'Authorization': `Bearer ${token}` }
  });
  return await response.json();
};
```

### 5.2 参考文档
- [spec.md](./spec.md)
- [architecture.md](./architecture.md)
- [db-schema.md](./db-schema.md)

### 5.3 变更记录
| 版本 | 日期 | 变更内容 | 变更人 |
|------|------|----------|--------|
| v1.0.0 | 2026-04-11 | 初始版本 | - |
| v1.1.0 | 2026-04-11 | 添加服务进度查询接口（方案C） | - |

---

**本文档已冻结，任何变更需经过变更控制流程。**