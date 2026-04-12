# 法律服务 CRM 系统 - 数据库设计文档

> 文档版本：v1.0.0
> 创建日期：2026-04-11
> 状态：已冻结（Frozen）
> 数据库：MySQL 8.0+

---

## 1. 数据库概述

### 1.1 数据库信息
- **数据库名**：`legal_crm`
- **字符集**：`utf8mb4`
- **排序规则**：`utf8mb4_unicode_ci`
- **存储引擎**：`InnoDB`

### 1.2 表清单

| 序号 | 表名 | 说明 | 数据量预估 |
|------|------|------|------------|
| 1 | users | 用户表 | 100-1000 |
| 2 | roles | 角色表 | 10-20 |
| 3 | permissions | 权限表 | 50-100 |
| 4 | role_permissions | 角色权限关联表 | 200-500 |
| 5 | user_roles | 用户角色关联表 | 200-1000 |
| 6 | customers | 客户表 | 10,000-100,000 |
| 7 | customer_tags | 客户标签表 | 50-200 |
| 8 | customer_tag_relations | 客户标签关联表 | 50,000-500,000 |
| 9 | follow_records | 跟进记录表 | 100,000-1,000,000 |
| 10 | customer_files | 客户资料表 | 50,000-500,000 |
| 11 | services | 服务表 | 50,000-500,000 |
| 12 | service_templates | 服务模板表 | 20-50 |
| 13 | service_stages | 服务节点表 | 200,000-2,000,000 |
| 14 | service_files | 服务文件表 | 100,000-1,000,000 |
| 15 | sales_opportunities | 销售机会表 | 20,000-200,000 |
| 16 | contracts | 合同表 | 20,000-200,000 |
| 17 | satisfaction_surveys | 满意度调查表 | 50,000-500,000 |
| 18 | survey_questions | 调查问题表 | 10-20 |
| 19 | survey_answers | 调查答案表 | 200,000-2,000,000 |
| 20 | approval_records | 审批记录表 | 10,000-100,000 |
| 21 | notifications | 通知消息表 | 100,000-1,000,000 |
| 22 | operation_logs | 操作日志表 | 1,000,000-10,000,000 |
| 23 | system_configs | 系统配置表 | 50-100 |
| 24 | pool_rules | 公海池规则表 | 5-10 |

### 1.3 ER图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              数据库ER关系图                                  │
└─────────────────────────────────────────────────────────────────────────────┘

    ┌─────────────┐         ┌─────────────┐         ┌─────────────┐
    │    users    │◄───────►│  user_roles │◄───────►│    roles    │
    └──────┬──────┘         └─────────────┘         └──────┬──────┘
           │                                               │
           │                                               ▼
           │                                        ┌─────────────┐
           │                                        │role_permissions
           │                                        └──────┬──────┘
           │                                               │
           │                                               ▼
           │                                         ┌─────────────┐
           │                                         │ permissions │
           │                                         └─────────────┘
           │
           │         ┌─────────────┐         ┌─────────────┐
           └────────►│  customers  │◄───────►│customer_tags│
                     └──────┬──────┘         └─────────────┘
                            │
           ┌────────────────┼────────────────┐
           │                │                │
           ▼                ▼                ▼
    ┌─────────────┐  ┌─────────────┐  ┌─────────────┐
    │follow_records│  │customer_files│  │   services  │
    └─────────────┘  └─────────────┘  └──────┬──────┘
                                              │
                     ┌────────────────────────┼────────────────────────┐
                     │                        │                        │
                     ▼                        ▼                        ▼
              ┌─────────────┐          ┌─────────────┐          ┌─────────────┐
              │service_stages│          │service_files│          │service_templates
              └─────────────┘          └─────────────┘          └─────────────┘

    ┌─────────────────────────────────────────────────────────────────────────┐
    │                         其他业务表                                      │
    │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐   │
    │  │sales_opportunities│  │  contracts  │  │satisfaction_surveys│  │approval_records│
    │  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘   │
    │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐                     │
    │  │notifications│  │operation_logs│  │system_configs│                     │
    │  └─────────────┘  └─────────────┘  └─────────────┘                     │
    └─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. 核心表设计

### 2.1 用户与权限模块

#### 2.1.1 users（用户表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| username | VARCHAR | 50 | 否 | - | 用户名（唯一） |
| email | VARCHAR | 100 | 否 | - | 邮箱（唯一） |
| phone | VARCHAR | 20 | 是 | NULL | 手机号 |
| password_hash | VARCHAR | 255 | 否 | - | 密码哈希 |
| real_name | VARCHAR | 50 | 是 | NULL | 真实姓名 |
| avatar | VARCHAR | 255 | 是 | NULL | 头像URL |
| department | VARCHAR | 50 | 是 | NULL | 部门 |
| position | VARCHAR | 50 | 是 | NULL | 职位 |
| status | TINYINT | - | 否 | 1 | 状态：0-禁用，1-启用 |
| is_superuser | TINYINT | - | 否 | 0 | 是否超级管理员 |
| last_login_at | DATETIME | - | 是 | NULL | 最后登录时间 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| updated_by | BIGINT | - | 是 | NULL | 更新人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除：0-否，1-是 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_username` (`username`)
- UNIQUE KEY `uk_email` (`email`)
- KEY `idx_phone` (`phone`)
- KEY `idx_status` (`status`)
- KEY `idx_is_deleted` (`is_deleted`)

---

#### 2.1.2 roles（角色表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| name | VARCHAR | 50 | 否 | - | 角色名称（唯一） |
| code | VARCHAR | 50 | 否 | - | 角色编码（唯一） |
| description | VARCHAR | 255 | 是 | NULL | 角色描述 |
| status | TINYINT | - | 否 | 1 | 状态：0-禁用，1-启用 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_name` (`name`)
- UNIQUE KEY `uk_code` (`code`)

---

#### 2.1.3 permissions（权限表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| name | VARCHAR | 50 | 否 | - | 权限名称 |
| code | VARCHAR | 100 | 否 | - | 权限编码（唯一） |
| type | VARCHAR | 20 | 否 | - | 类型：menu-菜单，button-按钮，api-接口 |
| parent_id | BIGINT | - | 是 | NULL | 父权限ID |
| path | VARCHAR | 255 | 是 | NULL | 路由路径/API路径 |
| icon | VARCHAR | 50 | 是 | NULL | 图标 |
| sort_order | INT | - | 否 | 0 | 排序顺序 |
| status | TINYINT | - | 否 | 1 | 状态 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_code` (`code`)
- KEY `idx_parent_id` (`parent_id`)
- KEY `idx_type` (`type`)

---

#### 2.1.4 role_permissions（角色权限关联表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| role_id | BIGINT | - | 否 | - | 角色ID |
| permission_id | BIGINT | - | 否 | - | 权限ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_role_permission` (`role_id`, `permission_id`)
- KEY `idx_role_id` (`role_id`)
- KEY `idx_permission_id` (`permission_id`)

**外键：**
- FOREIGN KEY (`role_id`) REFERENCES `roles` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`permission_id`) REFERENCES `permissions` (`id`) ON DELETE CASCADE

---

#### 2.1.5 user_roles（用户角色关联表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| user_id | BIGINT | - | 否 | - | 用户ID |
| role_id | BIGINT | - | 否 | - | 角色ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_user_role` (`user_id`, `role_id`)
- KEY `idx_user_id` (`user_id`)
- KEY `idx_role_id` (`role_id`)

**外键：**
- FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`role_id`) REFERENCES `roles` (`id`) ON DELETE CASCADE

---

### 2.2 客户管理模块

#### 2.2.1 customers（客户表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| customer_no | VARCHAR | 20 | 否 | - | 客户编号（唯一） |
| name | VARCHAR | 100 | 否 | - | 客户名称 |
| contact_name | VARCHAR | 50 | 是 | NULL | 联系人姓名 |
| contact_phone | VARCHAR | 20 | 是 | NULL | 联系人手机 |
| contact_email | VARCHAR | 100 | 是 | NULL | 联系人邮箱 |
| address | VARCHAR | 255 | 是 | NULL | 地址 |
| type | VARCHAR | 20 | 否 | - | 类型：enterprise-企业，individual-个人 |
| level | VARCHAR | 10 | 否 | 'C' | 等级：A/B/C |
| status | VARCHAR | 20 | 否 | 'potential' | 状态：potential-潜在客户，following-跟进中，cooperating-合作中，lost-已流失 |
| source | VARCHAR | 50 | 是 | NULL | 来源：online-线上咨询，offline-线下活动，referral-转介绍，other-其他 |
| industry | VARCHAR | 50 | 是 | NULL | 所属行业 |
| scale | VARCHAR | 20 | 是 | NULL | 企业规模 |
| owner_id | BIGINT | - | 是 | NULL | 负责人ID（销售） |
| is_in_pool | TINYINT | - | 否 | 0 | 是否在公海池：0-否，1-是 |
| pool_entered_at | DATETIME | - | 是 | NULL | 进入公海池时间 |
| last_follow_at | DATETIME | - | 是 | NULL | 最后跟进时间 |
| next_follow_at | DATETIME | - | 是 | NULL | 下次跟进时间 |
| remark | TEXT | - | 是 | NULL | 备注 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| updated_by | BIGINT | - | 是 | NULL | 更新人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_customer_no` (`customer_no`)
- KEY `idx_name` (`name`)
- KEY `idx_contact_phone` (`contact_phone`)
- KEY `idx_type` (`type`)
- KEY `idx_level` (`level`)
- KEY `idx_status` (`status`)
- KEY `idx_source` (`source`)
- KEY `idx_owner_id` (`owner_id`)
- KEY `idx_is_in_pool` (`is_in_pool`)
- KEY `idx_is_deleted` (`is_deleted`)
- KEY `idx_created_at` (`created_at`)

**外键：**
- FOREIGN KEY (`owner_id`) REFERENCES `users` (`id`) ON DELETE SET NULL

---

#### 2.2.2 customer_levels（客户等级配置表）【新增】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| level_code | VARCHAR | 20 | 否 | - | 等级编码（唯一） |
| level_name | VARCHAR | 50 | 否 | - | 等级名称 |
| description | VARCHAR | 255 | 是 | NULL | 等级描述 |
| criteria_config | JSON | - | 是 | NULL | 等级标准配置（如：年合同额范围） |
| color | VARCHAR | 10 | 否 | '#1890ff' | 等级颜色 |
| sort_order | INT | - | 否 | 0 | 排序顺序 |
| status | TINYINT | - | 否 | 1 | 状态：0-禁用，1-启用 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_level_code` (`level_code`)

**说明：**
- 支持完全自定义客户等级，如：VIP、重点、一般、潜在等
- 可配置自动分级规则（如：年合同额>50万自动为A级）

---

#### 2.2.3 customer_sources（客户来源配置表）【新增】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| source_code | VARCHAR | 50 | 否 | - | 来源编码（唯一） |
| source_name | VARCHAR | 100 | 否 | - | 来源名称 |
| description | VARCHAR | 255 | 是 | NULL | 来源描述 |
| parent_id | BIGINT | - | 是 | NULL | 父级来源ID |
| sort_order | INT | - | 否 | 0 | 排序顺序 |
| status | TINYINT | - | 否 | 1 | 状态：0-禁用，1-启用 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_source_code` (`source_code`)
- KEY `idx_parent_id` (`parent_id`)

**说明：**
- 支持完全自定义客户来源渠道
- 支持层级结构（如：线上推广 → 百度推广 → 百度搜索）

---

#### 2.2.4 customer_tags（客户标签表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| name | VARCHAR | 50 | 否 | - | 标签名称（唯一） |
| color | VARCHAR | 10 | 否 | '#1890ff' | 标签颜色 |
| description | VARCHAR | 255 | 是 | NULL | 标签描述 |
| sort_order | INT | - | 否 | 0 | 排序顺序 |
| status | TINYINT | - | 否 | 1 | 状态 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_name` (`name`)

---

#### 2.2.3 customer_tag_relations（客户标签关联表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| tag_id | BIGINT | - | 否 | - | 标签ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_customer_tag` (`customer_id`, `tag_id`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_tag_id` (`tag_id`)

**外键：**
- FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`tag_id`) REFERENCES `customer_tags` (`id`) ON DELETE CASCADE

---

#### 2.2.4 follow_records（跟进记录表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| follow_type | VARCHAR | 20 | 否 | - | 跟进类型：phone-电话，visit-拜访，email-邮件，wechat-微信，other-其他 |
| follow_content | TEXT | - | 否 | - | 跟进内容 |
| follow_result | VARCHAR | 20 | 是 | NULL | 跟进结果：interested-有意向，considering-考虑中，rejected-拒绝，other-其他 |
| next_follow_at | DATETIME | - | 是 | NULL | 下次跟进时间 |
| next_follow_content | VARCHAR | 500 | 是 | NULL | 下次跟进计划 |
| attachments | JSON | - | 是 | NULL | 附件列表 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_follow_type` (`follow_type`)
- KEY `idx_created_at` (`created_at`)
- KEY `idx_created_by` (`created_by`)

**外键：**
- FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON DELETE SET NULL

---

#### 2.2.5 customer_files（客户资料表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| file_name | VARCHAR | 255 | 否 | - | 文件名称 |
| file_path | VARCHAR | 500 | 否 | - | 文件路径 |
| file_size | BIGINT | - | 否 | 0 | 文件大小（字节） |
| file_type | VARCHAR | 50 | 否 | - | 文件类型 |
| description | VARCHAR | 500 | 是 | NULL | 文件描述 |
| category | VARCHAR | 50 | 是 | NULL | 文件分类 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_category` (`category`)

**外键：**
- FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`) ON DELETE CASCADE

---

### 2.3 服务管理模块

#### 2.3.1 services（服务表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| service_no | VARCHAR | 20 | 否 | - | 服务编号（唯一） |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| name | VARCHAR | 100 | 否 | - | 服务名称 |
| type | VARCHAR | 50 | 否 | - | 服务类型 |
| template_id | BIGINT | - | 是 | NULL | 服务模板ID |
| contract_id | BIGINT | - | 是 | NULL | 合同ID |
| status | VARCHAR | 20 | 否 | 'pending' | 状态：pending-待开始，processing-进行中，completed-已完成，cancelled-已取消 |
| cost | DECIMAL | 15,2 | 是 | NULL | 服务费用 |
| paid_amount | DECIMAL | 15,2 | 否 | 0.00 | 已支付金额 |
| start_date | DATE | - | 是 | NULL | 开始日期 |
| end_date | DATE | - | 是 | NULL | 结束日期 |
| progress | INT | - | 否 | 0 | 进度百分比（0-100） |
| description | TEXT | - | 是 | NULL | 服务描述 |
| owner_id | BIGINT | - | 是 | NULL | 负责人ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| updated_by | BIGINT | - | 是 | NULL | 更新人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_service_no` (`service_no`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_type` (`type`)
- KEY `idx_status` (`status`)
- KEY `idx_owner_id` (`owner_id`)
- KEY `idx_created_at` (`created_at`)

**外键：**
- FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`template_id`) REFERENCES `service_templates` (`id`) ON DELETE SET NULL
- FOREIGN KEY (`owner_id`) REFERENCES `users` (`id`) ON DELETE SET NULL

---

#### 2.3.2 service_templates（服务模板表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| name | VARCHAR | 100 | 否 | - | 模板名称（唯一） |
| type | VARCHAR | 50 | 否 | - | 服务类型 |
| description | TEXT | - | 是 | NULL | 模板描述 |
| stages_config | JSON | - | 否 | - | 节点配置（JSON数组） |
| status | TINYINT | - | 否 | 1 | 状态 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_name` (`name`)
- KEY `idx_type` (`type`)

---

#### 2.3.3 service_stages（服务节点表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| service_id | BIGINT | - | 否 | - | 服务ID |
| name | VARCHAR | 100 | 否 | - | 节点名称 |
| sort_order | INT | - | 否 | 0 | 排序顺序 |
| status | VARCHAR | 20 | 否 | 'pending' | 状态：pending-待开始，processing-进行中，completed-已完成 |
| start_date | DATE | - | 是 | NULL | 开始日期 |
| end_date | DATE | - | 是 | NULL | 结束日期 |
| description | TEXT | - | 是 | NULL | 节点描述 |
| completed_by | BIGINT | - | 是 | NULL | 完成人ID |
| completed_at | DATETIME | - | 是 | NULL | 完成时间 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_service_id` (`service_id`)
- KEY `idx_status` (`status`)

**外键：**
- FOREIGN KEY (`service_id`) REFERENCES `services` (`id`) ON DELETE CASCADE

---

#### 2.3.4 service_files（服务文件表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| service_id | BIGINT | - | 否 | - | 服务ID |
| stage_id | BIGINT | - | 是 | NULL | 节点ID |
| file_name | VARCHAR | 255 | 否 | - | 文件名称 |
| file_path | VARCHAR | 500 | 否 | - | 文件路径 |
| file_size | BIGINT | - | 否 | 0 | 文件大小 |
| file_type | VARCHAR | 50 | 否 | - | 文件类型 |
| description | VARCHAR | 500 | 是 | NULL | 文件描述 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_service_id` (`service_id`)
- KEY `idx_stage_id` (`stage_id`)

**外键：**
- FOREIGN KEY (`service_id`) REFERENCES `services` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`stage_id`) REFERENCES `service_stages` (`id`) ON DELETE SET NULL

---

#### 2.3.5 service_fees（服务费用记录表）【简化版，预留扩展】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| service_id | BIGINT | - | 否 | - | 服务ID |
| fee_type | VARCHAR | 50 | 是 | NULL | 费用类型（预留字段） |
| fee_name | VARCHAR | 100 | 是 | NULL | 费用名称 |
| estimated_amount | DECIMAL | 15,2 | 是 | NULL | 预估金额 |
| actual_amount | DECIMAL | 15,2 | 是 | NULL | 实际金额 |
| description | VARCHAR | 500 | 是 | NULL | 费用说明 |
| ext_data | JSON | - | 是 | NULL | 扩展数据（预留） |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_service_id` (`service_id`)

**说明：**
- 当前为简化版，仅记录基础费用信息
- 预留扩展字段，未来可扩展完整费用管理功能
- 完整功能包括：费用类型管理、计算方式、审批流程等

---

#### 2.3.6 payment_records（收款记录表）【核心表】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| service_id | BIGINT | - | 是 | NULL | 服务ID（可选） |
| contract_id | BIGINT | - | 否 | - | 合同ID（必须） |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| payment_no | VARCHAR | 50 | 否 | - | 收款单号（唯一） |
| payment_date | DATE | - | 否 | - | 收款日期 |
| payment_type | VARCHAR | 20 | 否 | - | 收款类型：deposit-定金, advance-预付款, progress-进度款, final-尾款, completion-完成款, share-分成款, other-其他 |
| amount | DECIMAL | 15,2 | 否 | - | 收款金额 |
| currency | VARCHAR | 10 | 否 | 'CNY' | 币种 |
| payment_method | VARCHAR | 50 | 是 | NULL | 支付方式：bank_transfer-银行转账, alipay-支付宝, wechat-微信, cash-现金, check-支票 |
| transaction_no | VARCHAR | 100 | 是 | NULL | 交易流水号 |
| bank_account | VARCHAR | 100 | 是 | NULL | 收款账户 |
| payer_name | VARCHAR | 100 | 是 | NULL | 付款方名称 |
| payer_account | VARCHAR | 100 | 是 | NULL | 付款方账户 |
| invoice_no | VARCHAR | 100 | 是 | NULL | 发票号码 |
| invoice_date | DATE | 是 | NULL | 开票日期 |
| reconciliation_status | VARCHAR | 20 | 否 | 'pending' | 核对状态：pending-待核对, confirmed-已核对, discrepancy-有差异 |
| reconciled_by | BIGINT | - | 是 | NULL | 核对人ID |
| reconciled_at | DATETIME | - | 是 | NULL | 核对时间 |
| reconciliation_remark | VARCHAR | 500 | 是 | NULL | 核对备注 |
| attachments | JSON | - | 是 | NULL | 附件（收款凭证、银行回单等） |
| remark | VARCHAR | 500 | 是 | NULL | 备注 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_by | BIGINT | - | 是 | NULL | 更新人ID |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_payment_no` (`payment_no`)
- KEY `idx_contract_id` (`contract_id`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_payment_date` (`payment_date`)
- KEY `idx_payment_type` (`payment_type`)
- KEY `idx_reconciliation_status` (`reconciliation_status`)

**说明：**
- 核心表，供财务人员核对收入
- 支持多种收款类型：预付、定金、进度款、尾款、分成等
- 支持收款核对功能

---

#### 2.3.7 payment_reconciliation_diffs（收款核对差异表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| payment_id | BIGINT | - | 否 | - | 收款记录ID |
| diff_type | VARCHAR | 50 | 否 | - | 差异类型：amount-金额差异, date-日期差异, account-账户差异, other-其他 |
| expected_value | VARCHAR | 255 | 是 | NULL | 预期值 |
| actual_value | VARCHAR | 255 | 是 | NULL | 实际值 |
| diff_amount | DECIMAL | 15,2 | 是 | NULL | 差异金额 |
| status | VARCHAR | 20 | 否 | 'open' | 处理状态：open-待处理, resolved-已解决 |
| resolved_by | BIGINT | - | 是 | NULL | 处理人ID |
| resolved_at | DATETIME | - | 是 | NULL | 处理时间 |
| remark | VARCHAR | 500 | 是 | NULL | 备注 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_payment_id` (`payment_id`)
- KEY `idx_status` (`status`)

---

### 2.4 销售管理模块

#### 2.4.1 sales_opportunities（销售机会表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| opportunity_no | VARCHAR | 20 | 否 | - | 机会编号（唯一） |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| name | VARCHAR | 100 | 否 | - | 机会名称 |
| stage | VARCHAR | 20 | 否 | 'lead' | 阶段：lead-线索，qualified-资质审核，proposal-方案报价，negotiation-谈判，closed_won-成交，closed_lost-流失 |
| source | VARCHAR | 50 | 是 | NULL | 来源 |
| expected_amount | DECIMAL | 15,2 | 是 | NULL | 预计金额 |
| expected_close_date | DATE | - | 是 | NULL | 预计成交日期 |
| actual_amount | DECIMAL | 15,2 | 是 | NULL | 实际成交金额 |
| actual_close_date | DATE | - | 是 | NULL | 实际成交日期 |
| win_probability | INT | - | 是 | NULL | 赢单概率（0-100） |
| description | TEXT | - | 是 | NULL | 机会描述 |
| lost_reason | VARCHAR | 255 | 是 | NULL | 流失原因 |
| owner_id | BIGINT | - | 是 | NULL | 负责人ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| updated_by | BIGINT | - | 是 | NULL | 更新人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_opportunity_no` (`opportunity_no`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_stage` (`stage`)
- KEY `idx_owner_id` (`owner_id`)
- KEY `idx_created_at` (`created_at`)

**外键：**
- FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`owner_id`) REFERENCES `users` (`id`) ON DELETE SET NULL

---

#### 2.4.2 contracts（合同表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| contract_no | VARCHAR | 20 | 否 | - | 合同编号（唯一） |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| opportunity_id | BIGINT | - | 是 | NULL | 销售机会ID |
| name | VARCHAR | 100 | 否 | - | 合同名称 |
| type | VARCHAR | 50 | 否 | - | 合同类型 |
| amount | DECIMAL | 15,2 | 否 | 0.00 | 合同金额 |
| start_date | DATE | - | 否 | - | 开始日期 |
| end_date | DATE | - | 否 | - | 结束日期 |
| status | VARCHAR | 20 | 否 | 'draft' | 状态：draft-草稿，pending-待签署，active-生效中，expired-已过期，terminated-已终止 |
| sign_date | DATE | - | 是 | NULL | 签署日期 |
| file_path | VARCHAR | 500 | 是 | NULL | 合同文件路径 |
| reminder_days | INT | - | 是 | 30 | 到期提醒天数 |
| description | TEXT | - | 是 | NULL | 合同描述 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| updated_by | BIGINT | - | 是 | NULL | 更新人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_contract_no` (`contract_no`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_opportunity_id` (`opportunity_id`)
- KEY `idx_status` (`status`)
- KEY `idx_end_date` (`end_date`)

**外键：**
- FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`opportunity_id`) REFERENCES `sales_opportunities` (`id`) ON DELETE SET NULL

---

#### 2.4.3 contract_payment_plans（合同收款计划表）【新增】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| contract_id | BIGINT | - | 否 | - | 合同ID |
| stage_name | VARCHAR | 100 | 否 | - | 阶段名称：如"签约时"、"完成50%"、"项目完成"等 |
| stage_order | INT | - | 否 | 0 | 阶段顺序 |
| payment_type | VARCHAR | 20 | 否 | - | 收款类型：deposit-定金, advance-预付款, progress-进度款, final-尾款, completion-完成款, share-分成款 |
| trigger_condition | VARCHAR | 255 | 是 | NULL | 触发条件：如"合同签署后3日内"、"服务完成50%"等 |
| planned_amount | DECIMAL | 15,2 | 否 | - | 计划收款金额 |
| planned_date | DATE | 是 | NULL | 计划收款日期 |
| actual_payment_id | BIGINT | - | 是 | NULL | 实际收款记录ID |
| actual_amount | DECIMAL | 15,2 | 是 | NULL | 实际收款金额 |
| actual_date | DATE | 是 | NULL | 实际收款日期 |
| status | VARCHAR | 20 | 否 | 'pending' | 状态：pending-待收款, invoiced-已开票, paid-已收款, overdue-逾期 |
| share_ratio | DECIMAL | 5,2 | 是 | NULL | 分成比例（%） |
| share_base_amount | DECIMAL | 15,2 | 是 | NULL | 分成基数 |
| remark | VARCHAR | 500 | 是 | NULL | 备注 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_contract_id` (`contract_id`)
- KEY `idx_status` (`status`)

**说明：**
- 支持多种合同收款场景：预付、定金、进度款、尾款、后置分成等
- 支持收款计划与实际收款关联
- 支持逾期提醒

---

#### 2.4.4 payment_reminders（收款提醒表）【新增】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| contract_id | BIGINT | - | 否 | - | 合同ID |
| payment_plan_id | BIGINT | - | 是 | NULL | 收款计划ID |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| reminder_type | VARCHAR | 20 | 否 | - | 提醒类型：before-到期前提醒, overdue-逾期提醒 |
| planned_date | DATE | - | 否 | - | 计划收款日期 |
| reminder_date | DATE | - | 否 | - | 提醒日期 |
| amount | DECIMAL | 15,2 | - | - | 应收金额 |
| status | VARCHAR | 20 | 否 | 'pending' | 状态：pending-待提醒, sent-已发送, confirmed-已确认, dismissed-已忽略 |
| notification_method | VARCHAR | 50 | 是 | NULL | 通知方式：system-系统通知, email-邮件, sms-短信 |
| notification_content | TEXT | 是 | NULL | 通知内容 |
| sent_at | DATETIME | 是 | NULL | 发送时间 |
| sent_by | BIGINT | - | 是 | NULL | 发送人ID（手动发送时） |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_contract_id` (`contract_id`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_status` (`status`)
- KEY `idx_reminder_date` (`reminder_date`)

**说明：**
- 支持自动提醒和手动提醒
- 支持到期前提醒和逾期提醒
- 支持多种通知方式

---

### 2.5 满意度调查模块

#### 2.5.1 satisfaction_surveys（满意度调查表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| survey_no | VARCHAR | 20 | 否 | - | 调查编号（唯一） |
| customer_id | BIGINT | - | 否 | - | 客户ID |
| service_id | BIGINT | - | 是 | NULL | 服务ID |
| title | VARCHAR | 100 | 否 | - | 调查标题 |
| nps_score | INT | - | 是 | NULL | NPS评分（0-10） |
| satisfaction_score | INT | - | 是 | NULL | 满意度评分（1-5） |
| status | VARCHAR | 20 | 否 | 'pending' | 状态：pending-待填写，completed-已完成，expired-已过期 |
| expire_date | DATE | - | 是 | NULL | 过期日期 |
| feedback | TEXT | - | 是 | NULL | 反馈意见 |
| submitted_at | DATETIME | - | 是 | NULL | 提交时间 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |
| created_by | BIGINT | - | 是 | NULL | 创建人ID |
| is_deleted | TINYINT | - | 否 | 0 | 是否删除 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_survey_no` (`survey_no`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_service_id` (`service_id`)
- KEY `idx_status` (`status`)

**外键：**
- FOREIGN KEY (`customer_id`) REFERENCES `customers` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`service_id`) REFERENCES `services` (`id`) ON DELETE SET NULL

---

#### 2.5.2 survey_questions（调查问题表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| question | VARCHAR | 255 | 否 | - | 问题内容 |
| type | VARCHAR | 20 | 否 | 'rating' | 类型：rating-评分，text-文本，choice-选择 |
| options | JSON | - | 是 | NULL | 选项（JSON数组） |
| sort_order | INT | - | 否 | 0 | 排序顺序 |
| is_required | TINYINT | - | 否 | 1 | 是否必填 |
| status | TINYINT | - | 否 | 1 | 状态 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_type` (`type`)

---

#### 2.5.3 survey_answers（调查答案表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| survey_id | BIGINT | - | 否 | - | 调查ID |
| question_id | BIGINT | - | 否 | - | 问题ID |
| answer | TEXT | - | 是 | NULL | 答案内容 |
| score | INT | - | 是 | NULL | 评分值 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_survey_id` (`survey_id`)
- KEY `idx_question_id` (`question_id`)

**外键：**
- FOREIGN KEY (`survey_id`) REFERENCES `satisfaction_surveys` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`question_id`) REFERENCES `survey_questions` (`id`) ON DELETE CASCADE

---

### 2.6 系统管理模块

#### 2.6.1 approval_records（审批记录表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| approval_no | VARCHAR | 20 | 否 | - | 审批编号（唯一） |
| approval_type | VARCHAR | 50 | 否 | - | 审批类型：customer_delete-客户删除，customer_transfer-客户转移 |
| business_id | BIGINT | - | 否 | - | 业务ID |
| business_type | VARCHAR | 50 | 否 | - | 业务类型 |
| applicant_id | BIGINT | - | 否 | - | 申请人ID |
| approver_id | BIGINT | - | 是 | NULL | 审批人ID |
| status | VARCHAR | 20 | 否 | 'pending' | 状态：pending-待审批，approved-已通过，rejected-已拒绝 |
| remark | TEXT | - | 是 | NULL | 审批备注 |
| approved_at | DATETIME | - | 是 | NULL | 审批时间 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_approval_no` (`approval_no`)
- KEY `idx_approval_type` (`approval_type`)
- KEY `idx_status` (`status`)
- KEY `idx_applicant_id` (`applicant_id`)
- KEY `idx_approver_id` (`approver_id`)

**外键：**
- FOREIGN KEY (`applicant_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
- FOREIGN KEY (`approver_id`) REFERENCES `users` (`id`) ON DELETE SET NULL

---

#### 2.6.2 notifications（通知消息表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| user_id | BIGINT | - | 否 | - | 接收用户ID |
| title | VARCHAR | 100 | 否 | - | 通知标题 |
| content | TEXT | - | 否 | - | 通知内容 |
| type | VARCHAR | 20 | 否 | 'system' | 类型：system-系统，task-任务，reminder-提醒 |
| is_read | TINYINT | - | 否 | 0 | 是否已读 |
| read_at | DATETIME | - | 是 | NULL | 阅读时间 |
| business_type | VARCHAR | 50 | 是 | NULL | 关联业务类型 |
| business_id | BIGINT | - | 是 | NULL | 关联业务ID |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_user_id` (`user_id`)
- KEY `idx_type` (`type`)
- KEY `idx_is_read` (`is_read`)
- KEY `idx_created_at` (`created_at`)

**外键：**
- FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE

---

#### 2.6.3 operation_logs（操作日志表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| user_id | BIGINT | - | 是 | NULL | 操作用户ID |
| username | VARCHAR | 50 | 是 | NULL | 操作用户名 |
| operation | VARCHAR | 100 | 否 | - | 操作类型 |
| module | VARCHAR | 50 | 否 | - | 操作模块 |
| description | VARCHAR | 500 | 是 | NULL | 操作描述 |
| request_method | VARCHAR | 10 | 是 | NULL | 请求方法 |
| request_url | VARCHAR | 500 | 是 | NULL | 请求URL |
| request_params | JSON | - | 是 | NULL | 请求参数 |
| response_data | JSON | - | 是 | NULL | 响应数据 |
| ip_address | VARCHAR | 50 | 是 | NULL | IP地址 |
| user_agent | VARCHAR | 500 | 是 | NULL | 用户代理 |
| execution_time | INT | - | 是 | NULL | 执行时间（毫秒） |
| status | TINYINT | - | 否 | 1 | 状态：0-失败，1-成功 |
| error_message | TEXT | - | 是 | NULL | 错误信息 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_user_id` (`user_id`)
- KEY `idx_operation` (`operation`)
- KEY `idx_module` (`module`)
- KEY `idx_created_at` (`created_at`)

---

#### 2.6.4 system_configs（系统配置表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| config_key | VARCHAR | 100 | 否 | - | 配置键（唯一） |
| config_value | TEXT | - | 是 | NULL | 配置值 |
| config_type | VARCHAR | 20 | 否 | 'string' | 类型：string-字符串，number-数字，boolean-布尔，json-JSON |
| description | VARCHAR | 255 | 是 | NULL | 配置描述 |
| is_system | TINYINT | - | 否 | 0 | 是否系统配置 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_config_key` (`config_key`)

---

#### 2.6.5 pool_rules（公海池规则表）

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| name | VARCHAR | 50 | 否 | - | 规则名称 |
| rule_type | VARCHAR | 20 | 否 | - | 规则类型：auto_recycle-自动回收，manual_recycle-手动回收 |
| recycle_days | INT | - | 是 | NULL | 回收天数（未跟进自动回收） |
| max_customers | INT | - | 是 | NULL | 最大客户数限制 |
| description | VARCHAR | 255 | 是 | NULL | 规则描述 |
| status | TINYINT | - | 否 | 1 | 状态 |
| created_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | - | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_rule_type` (`rule_type`)

---

## 3. 数据库优化

### 3.1 索引策略
- 所有主键自动创建聚簇索引
- 外键字段自动创建索引
- 查询频繁的字段创建索引
- 联合索引遵循最左前缀原则
- 定期分析慢查询，优化索引

### 3.2 分区策略
- 操作日志表按时间分区（每月一个分区）
- 跟进记录表按时间分区（每季度一个分区）

### 3.3 归档策略
- 操作日志保留1年，超过自动归档
- 已删除数据保留90天，之后物理删除

---

## 4. 预留扩展表（P3功能）

> 以下表结构为**远期扩展功能预留**，当前版本仅创建表结构，不实现相关功能。
> 预留功能：进度通知模板化配置

### 4.1 notification_templates（通知模板表）【预留】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| template_code | VARCHAR | 50 | 否 | - | 模板编码（唯一） |
| template_name | VARCHAR | 100 | 否 | - | 模板名称 |
| description | VARCHAR | 255 | 是 | NULL | 模板描述 |
| template_type | VARCHAR | 20 | 否 | - | 模板类型：system-系统通知, email-邮件, sms-短信 |
| trigger_event | VARCHAR | 50 | 否 | - | 触发事件 |
| title_template | VARCHAR | 200 | 是 | NULL | 标题模板 |
| content_template | TEXT | 否 | - | 内容模板 |
| variables_config | JSON | 是 | NULL | 变量配置 |
| status | TINYINT | 否 | 1 | 状态：0-禁用，1-启用 |
| created_at | DATETIME | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- UNIQUE KEY `uk_template_code` (`template_code`)
- KEY `idx_trigger_event` (`trigger_event`)

**说明：**
- **状态：预留，当前不实现**
- 用于远期扩展进度通知模板化配置功能
- 支持自定义通知模板和触发规则

---

### 4.2 notification_rules（通知规则表）【预留】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| template_id | BIGINT | 否 | - | 模板ID |
| rule_name | VARCHAR | 100 | 否 | - | 规则名称 |
| trigger_conditions | JSON | 是 | NULL | 触发条件 |
| recipients_config | JSON | 否 | - | 接收人配置 |
| send_timing | VARCHAR | 20 | 否 | 'immediate' | 发送时机 |
| send_delay_minutes | INT | 否 | 0 | 延迟发送分钟数 |
| scheduled_time | TIME | 是 | NULL | 定时发送时间 |
| send_channels | JSON | 是 | NULL | 发送渠道 |
| status | TINYINT | 否 | 1 | 状态 |
| created_at | DATETIME | 否 | CURRENT_TIMESTAMP | 创建时间 |
| updated_at | DATETIME | 否 | CURRENT_TIMESTAMP | 更新时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_template_id` (`template_id`)

**说明：**
- **状态：预留，当前不实现**
- 用于配置通知触发规则和接收人

---

### 4.3 notification_logs（通知发送记录表）【预留】

| 字段名 | 类型 | 长度 | 是否为空 | 默认值 | 说明 |
|--------|------|------|----------|--------|------|
| id | BIGINT | - | 否 | 自增 | 主键 |
| template_id | BIGINT | 是 | NULL | 模板ID |
| rule_id | BIGINT | 是 | NULL | 规则ID |
| service_id | BIGINT | 是 | NULL | 服务ID |
| customer_id | BIGINT | 是 | NULL | 客户ID |
| recipient_type | VARCHAR | 20 | 是 | NULL | 接收人类型 |
| recipient_id | BIGINT | 是 | NULL | 接收人ID |
| recipient_name | VARCHAR | 100 | 是 | NULL | 接收人名称 |
| title | VARCHAR | 200 | 是 | NULL | 通知标题 |
| content | TEXT | 是 | NULL | 通知内容 |
| channel | VARCHAR | 20 | 是 | NULL | 发送渠道 |
| status | VARCHAR | 20 | 否 | 'pending' | 发送状态 |
| scheduled_at | DATETIME | 是 | NULL | 计划发送时间 |
| sent_at | DATETIME | 是 | NULL | 实际发送时间 |
| read_at | DATETIME | 是 | NULL | 阅读时间 |
| error_message | TEXT | 是 | NULL | 错误信息 |
| retry_count | INT | 否 | 0 | 重试次数 |
| ext_data | JSON | 是 | NULL | 扩展数据 |
| created_at | DATETIME | 否 | CURRENT_TIMESTAMP | 创建时间 |

**索引：**
- PRIMARY KEY (`id`)
- KEY `idx_service_id` (`service_id`)
- KEY `idx_customer_id` (`customer_id`)
- KEY `idx_status` (`status`)

**说明：**
- **状态：预留，当前不实现**
- 用于记录通知发送历史

---

## 5. 数据字典

### 4.1 枚举值定义

#### 客户类型（customer.type）
| 值 | 说明 |
|----|------|
| enterprise | 企业客户 |
| individual | 个人客户 |

#### 客户等级（customer.level）
| 值 | 说明 |
|----|------|
| A | A级客户（重要） |
| B | B级客户（一般） |
| C | C级客户（潜在） |

#### 客户状态（customer.status）
| 值 | 说明 |
|----|------|
| potential | 潜在客户 |
| following | 跟进中 |
| cooperating | 合作中 |
| lost | 已流失 |

#### 服务状态（service.status）
| 值 | 说明 |
|----|------|
| pending | 待开始 |
| processing | 进行中 |
| completed | 已完成 |
| cancelled | 已取消 |

#### 销售阶段（sales_opportunity.stage）
| 值 | 说明 |
|----|------|
| lead | 线索 |
| qualified | 资质审核 |
| proposal | 方案报价 |
| negotiation | 谈判 |
| closed_won | 成交 |
| closed_lost | 流失 |

---

## 5. 性能优化设计

### 5.1 服务进度查询优化方案（方案C：混合方案）

#### 5.1.1 设计目标
- 支持复杂服务进度查询
- 保证数据一致性
- 优化查询性能
- 降低维护成本

#### 5.1.2 数据库视图（逻辑视图）

```sql
-- 服务进度视图（逻辑视图，不存储数据）
CREATE VIEW v_service_progress AS
SELECT 
    s.id as service_id,
    s.service_no,
    s.name as service_name,
    s.status,
    s.progress as overall_progress,
    s.cost,
    s.paid_amount,
    c.id as customer_id,
    c.name as customer_name,
    c.contact_name as customer_contact,
    c.contact_phone as customer_phone,
    c.level as customer_level,
    u.id as owner_id,
    u.real_name as owner_name,
    -- 合同信息
    ct.id as contract_id,
    ct.amount as contract_amount,
    ct.start_date as contract_start_date,
    ct.end_date as contract_end_date,
    -- 当前节点信息
    (SELECT ss.name 
     FROM service_stages ss 
     WHERE ss.service_id = s.id AND ss.status = 'processing'
     ORDER BY ss.sort_order LIMIT 1) as current_stage,
    (SELECT ss.status
     FROM service_stages ss 
     WHERE ss.service_id = s.id AND ss.status = 'processing'
     ORDER BY ss.sort_order LIMIT 1) as current_stage_status,
    -- 动态字段值（JSON聚合）
    (SELECT JSON_OBJECTAGG(dfv.field_code, dfv.field_value)
     FROM dynamic_field_values dfv
     WHERE dfv.entity_type = 'service' AND dfv.entity_id = s.id) as dynamic_values,
    -- 统计信息
    (SELECT COUNT(*) FROM service_stages WHERE service_id = s.id) as total_stages,
    (SELECT COUNT(*) FROM service_stages WHERE service_id = s.id AND status = 'completed') as completed_stages,
    -- 时间节点
    s.start_date,
    s.end_date,
    s.created_at,
    s.updated_at
FROM services s
JOIN customers c ON s.customer_id = c.id
LEFT JOIN users u ON s.owner_id = u.id
LEFT JOIN contracts ct ON s.contract_id = ct.id
WHERE s.is_deleted = 0;
```

#### 5.1.3 缓存失效记录表

```sql
-- 缓存失效记录表（用于触发缓存刷新）
CREATE TABLE cache_invalidation_log (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    entity_type VARCHAR(50) NOT NULL COMMENT '实体类型：service-服务, customer-客户',
    entity_id BIGINT NOT NULL COMMENT '实体ID',
    action VARCHAR(50) NOT NULL COMMENT '操作类型：update-更新, delete-删除, stage_update-节点更新',
    reason VARCHAR(255) DEFAULT NULL COMMENT '失效原因',
    is_processed TINYINT NOT NULL DEFAULT 0 COMMENT '是否已处理：0-否，1-是',
    processed_at DATETIME DEFAULT NULL COMMENT '处理时间',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_entity (entity_type, entity_id),
    KEY idx_is_processed (is_processed),
    KEY idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='缓存失效记录表';
```

#### 5.1.4 触发器设计（自动记录缓存失效）

```sql
-- 服务状态变更时，记录缓存失效
DELIMITER //

CREATE TRIGGER trg_service_update_cache
AFTER UPDATE ON services
FOR EACH ROW
BEGIN
    IF OLD.status != NEW.status 
       OR OLD.progress != NEW.progress 
       OR OLD.owner_id != NEW.owner_id THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason, created_at)
        VALUES ('service', NEW.id, 'update', '服务状态/进度/负责人变更', NOW());
    END IF;
END //

CREATE TRIGGER trg_stage_update_cache
AFTER UPDATE ON service_stages
FOR EACH ROW
BEGIN
    IF OLD.status != NEW.status THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason, created_at)
        VALUES ('service', NEW.service_id, 'stage_update', '服务节点状态变更', NOW());
    END IF;
END //

CREATE TRIGGER trg_dynamic_field_update_cache
AFTER INSERT ON dynamic_field_values
FOR EACH ROW
BEGIN
    IF NEW.entity_type = 'service' THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason, created_at)
        VALUES ('service', NEW.entity_id, 'update', '动态字段值变更', NOW());
    END IF;
END //

DELIMITER ;
```

#### 5.1.5 索引优化策略

```sql
-- 服务表复合索引（用于进度查询）
CREATE INDEX idx_service_progress_query ON services(
    is_deleted, 
    status, 
    owner_id, 
    customer_id
) COMMENT '服务进度查询优化索引';

-- 服务节点表复合索引
CREATE INDEX idx_stage_service_status ON service_stages(
    service_id, 
    status, 
    sort_order
) COMMENT '服务节点查询优化索引';

-- 动态字段值表复合索引
CREATE INDEX idx_dynamic_field_entity ON dynamic_field_values(
    entity_type, 
    entity_id, 
    field_code
) COMMENT '动态字段值查询优化索引';
```

### 5.2 缓存策略

#### 5.2.1 Redis缓存Key设计

```
# 服务进度缓存
service:progress:{service_id} -> JSON

# 服务列表缓存（按条件）
service:list:{hash} -> JSON

# 客户进度缓存
customer:progress:{customer_id} -> JSON
```

#### 5.2.2 缓存过期策略

| 数据类型 | 缓存时间 | 更新策略 |
|----------|----------|----------|
| 服务进度详情 | 1小时 | 主动失效 |
| 服务列表 | 10分钟 | 定时刷新 |
| 动态字段值 | 30分钟 | 主动失效 |

---

## 6. 附录

### 5.1 参考文档
- [spec.md](./spec.md)
- [architecture.md](./architecture.md)
- [api-spec.md](./api-spec.md)

### 5.2 变更记录
| 版本 | 日期 | 变更内容 | 变更人 |
|------|------|----------|--------|
| v1.0.0 | 2026-04-11 | 初始版本 | - |

---

**本文档已冻结，任何变更需经过变更控制流程。**

### 6.1 参考文档
- [spec.md](./spec.md)
- [architecture.md](./architecture.md)
- [api-spec.md](./api-spec.md)

### 6.2 变更记录
| 版本 | 日期 | 变更内容 | 变更人 |
|------|------|----------|--------|
| v1.0.0 | 2026-04-11 | 初始版本 | - |
| v1.1.0 | 2026-04-11 | 添加服务进度查询优化方案（方案C） | - |