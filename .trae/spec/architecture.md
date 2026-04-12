# 法律服务 CRM 系统 - 架构设计文档

> 文档版本：v1.0.0
> 创建日期：2026-04-11
> 状态：已冻结（Frozen）

---

## 1. 架构概述

### 1.1 架构目标
- **高可用性**：系统可用性达到99.9%
- **高性能**：API响应时间 < 500ms，页面加载 < 2s
- **可扩展性**：支持水平扩展，应对业务增长
- **安全性**：企业级安全防护，符合合规要求
- **可维护性**：模块化设计，易于维护和升级

### 1.2 架构风格
采用**分层架构** + **微服务化思想**的混合架构：
- 单体应用部署，但内部按模块解耦
- 前后端分离，通过RESTful API通信
- 数据库按业务域划分，避免单表过大

---

## 2. 系统架构图

### 2.1 整体架构

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              接入层（Access Layer）                          │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         CDN + WAF                                   │   │
│  │              （静态资源加速 + Web应用防火墙）                         │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                            网关层（Gateway Layer）                           │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         Nginx                                       │   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌───────────┐ │   │
│  │  │  负载均衡    │  │  SSL终止    │  │  静态资源    │  │  限流熔断  │ │   │
│  │  └─────────────┘  └─────────────┘  └─────────────┘  └───────────┘ │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
              ┌───────────────────────┴───────────────────────┐
              ▼                                               ▼
┌─────────────────────────────────┐      ┌─────────────────────────────────┐
│      前端应用层                  │      │      后端服务层                  │
│  ┌─────────────────────────┐   │      │  ┌─────────────────────────┐   │
│  │    Vue 3 SPA应用         │   │      │  │    FastAPI应用          │   │
│  │  ┌─────────────────┐   │   │      │  │  ┌─────────────────┐   │   │
│  │  │  Element Plus   │   │   │      │  │  │   API路由层      │   │   │
│  │  │  Pinia Store    │   │   │      │  │  │   业务逻辑层     │   │   │
│  │  │  Vue Router     │   │   │      │  │  │   数据访问层     │   │   │
│  │  │  Axios HTTP     │   │   │      │  │  │   中间件层       │   │   │
│  │  │  ECharts        │   │   │      │  │  └─────────────────┘   │   │
│  │  └─────────────────┘   │   │      │  └─────────────────────────┘   │
│  └─────────────────────────┘   │      └─────────────────────────────────┘
└─────────────────────────────────┘                      │
                                                         ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                            数据层（Data Layer）                              │
│  ┌─────────────────────────┐      ┌─────────────────────────┐              │
│  │      MySQL 8.0          │      │      Redis 7.0          │              │
│  │  ┌─────────────────┐   │      │  ┌─────────────────┐   │              │
│  │  │   业务数据库     │   │      │  │   会话缓存       │   │              │
│  │  │   主从复制       │   │      │  │   热点数据       │   │              │
│  │  │   读写分离       │   │      │  │   分布式锁       │   │              │
│  │  └─────────────────┘   │      │  └─────────────────┘   │              │
│  └─────────────────────────┘      └─────────────────────────┘              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 部署架构

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              生产环境部署架构                                │
│                                                                             │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         Docker Compose                              │   │
│  │                                                                     │   │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌───────────┐ │   │
│  │  │   Nginx     │  │   Backend   │  │   MySQL     │  │   Redis   │ │   │
│  │  │   (80/443)  │  │   (8000)    │  │   (3306)    │  │   (6379)  │ │   │
│  │  └─────────────┘  └─────────────┘  └─────────────┘  └───────────┘ │   │
│  │                                                                     │   │
│  │  ┌─────────────┐  ┌─────────────┐                                  │   │
│  │  │   Frontend  │  │   Volumes   │                                  │   │
│  │  │   (80)      │  │   (数据持久化)│                                  │   │
│  │  └─────────────┘  └─────────────┘                                  │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                                                             │
│  外部依赖：                                                                 │
│  - 云服务器（推荐：阿里云ECS/腾讯云CVM）                                     │
│  - 域名 + SSL证书                                                           │
│  - 对象存储（可选：阿里云OSS/腾讯云COS）                                     │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. 前端架构

### 3.1 技术栈
- **框架**：Vue 3.4+（Composition API）
- **构建工具**：Vite 5.0+
- **UI组件库**：Element Plus 2.5+
- **状态管理**：Pinia 2.1+
- **路由**：Vue Router 4.2+
- **HTTP客户端**：Axios 1.6+
- **图表库**：ECharts 5.4+
- **工具库**：VueUse、Day.js、Lodash-es

### 3.2 目录结构

```
frontend/
├── public/                      # 静态资源
│   └── favicon.ico
├── src/
│   ├── api/                     # API接口封装
│   │   ├── auth.js             # 认证相关API
│   │   ├── customer.js         # 客户管理API
│   │   ├── service.js          # 服务管理API
│   │   ├── opportunity.js      # 销售机会API
│   │   ├── survey.js           # 满意度调查API
│   │   ├── report.js           # 报表统计API
│   │   ├── user.js             # 用户管理API
│   │   └── index.js            # API统一导出
│   ├── assets/                  # 资源文件
│   │   ├── images/
│   │   └── styles/
│   ├── components/              # 公共组件
│   │   ├── common/             # 通用组件
│   │   │   ├── AppHeader.vue
│   │   │   ├── AppSidebar.vue
│   │   │   ├── DataTable.vue
│   │   │   ├── SearchForm.vue
│   │   │   └── Pagination.vue
│   │   ├── charts/             # 图表组件
│   │   │   ├── LineChart.vue
│   │   │   ├── BarChart.vue
│   │   │   ├── PieChart.vue
│   │   │   └── FunnelChart.vue
│   │   └── business/           # 业务组件
│   │       ├── CustomerTable.vue
│   │       ├── CustomerForm.vue
│   │       ├── ServiceTimeline.vue
│   │       └── OpportunityFunnel.vue
│   ├── composables/             # 组合式函数
│   │   ├── useAuth.js          # 认证相关
│   │   ├── useTable.js         # 表格逻辑
│   │   ├── useForm.js          # 表单逻辑
│   │   └── useChart.js         # 图表逻辑
│   ├── directives/              # 自定义指令
│   │   ├── permission.js       # 权限指令
│   │   └── debounce.js         # 防抖指令
│   ├── layouts/                 # 布局组件
│   │   ├── DefaultLayout.vue   # 默认布局
│   │   ├── AuthLayout.vue      # 认证布局
│   │   └── BlankLayout.vue     # 空白布局
│   ├── router/                  # 路由配置
│   │   ├── index.js            # 路由入口
│   │   ├── routes.js           # 路由定义
│   │   └── guards.js           # 路由守卫
│   ├── stores/                  # 状态管理（Pinia）
│   │   ├── index.js            # Store入口
│   │   ├── user.js             # 用户状态
│   │   ├── app.js              # 应用状态
│   │   ├── customer.js         # 客户状态
│   │   └── permission.js       # 权限状态
│   ├── utils/                   # 工具函数
│   │   ├── request.js          # HTTP请求封装
│   │   ├── auth.js             # 认证工具
│   │   ├── validate.js         # 表单验证
│   │   ├── format.js           # 数据格式化
│   │   ├── export.js           # 数据导出
│   │   └── storage.js          # 本地存储
│   ├── views/                   # 页面视图
│   │   ├── dashboard/          # 首页仪表盘
│   │   │   └── Index.vue
│   │   ├── customer/           # 客户管理
│   │   │   ├── List.vue
│   │   │   ├── Detail.vue
│   │   │   └── Form.vue
│   │   ├── service/            # 服务管理
│   │   │   ├── List.vue
│   │   │   └── Detail.vue
│   │   ├── opportunity/        # 销售机会
│   │   │   ├── List.vue
│   │   │   └── Funnel.vue
│   │   ├── survey/             # 满意度调查
│   │   │   └── List.vue
│   │   ├── report/             # 报表统计
│   │   │   └── Index.vue
│   │   ├── system/             # 系统管理
│   │   │   ├── User.vue
│   │   │   ├── Role.vue
│   │   │   └── Setting.vue
│   │   ├── auth/               # 认证页面
│   │   │   ├── Login.vue
│   │   │   └── Register.vue
│   │   └── error/              # 错误页面
│   │       ├── 404.vue
│   │       └── 500.vue
│   ├── App.vue                  # 根组件
│   └── main.js                  # 应用入口
├── .env                         # 环境变量
├── .env.development             # 开发环境变量
├── .env.production              # 生产环境变量
├── index.html                   # HTML模板
├── package.json                 # 依赖配置
├── vite.config.js               # Vite配置
└── eslint.config.js             # ESLint配置
```

### 3.3 状态管理设计

```javascript
// stores/user.js - 用户状态
export const useUserStore = defineStore('user', {
  state: () => ({
    token: null,
    userInfo: null,
    permissions: [],
    roles: []
  }),
  getters: {
    isLoggedIn: (state) => !!state.token,
    hasPermission: (state) => (permission) => {
      return state.permissions.includes(permission)
    }
  },
  actions: {
    async login(credentials) {
      // 登录逻辑
    },
    async logout() {
      // 登出逻辑
    },
    async fetchUserInfo() {
      // 获取用户信息
    }
  },
  persist: true // 持久化存储
})

// stores/customer.js - 客户状态
export const useCustomerStore = defineStore('customer', {
  state: () => ({
    list: [],
    total: 0,
    currentCustomer: null,
    filters: {},
    loading: false
  }),
  actions: {
    async fetchList(params) {
      // 获取客户列表
    },
    async fetchDetail(id) {
      // 获取客户详情
    },
    async create(data) {
      // 创建客户
    },
    async update(id, data) {
      // 更新客户
    },
    async delete(id) {
      // 删除客户
    }
  }
})
```

### 3.4 路由设计

```javascript
// router/routes.js
export const routes = [
  {
    path: '/',
    component: DefaultLayout,
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/dashboard/Index.vue'),
        meta: { title: '首页', icon: 'Home', requiresAuth: true }
      },
      {
        path: 'customer',
        name: 'Customer',
        meta: { title: '客户管理', icon: 'User', requiresAuth: true },
        children: [
          {
            path: 'list',
            name: 'CustomerList',
            component: () => import('@/views/customer/List.vue'),
            meta: { title: '客户列表', requiresAuth: true }
          },
          {
            path: 'detail/:id',
            name: 'CustomerDetail',
            component: () => import('@/views/customer/Detail.vue'),
            meta: { title: '客户详情', requiresAuth: true, hidden: true }
          }
        ]
      }
      // ... 其他路由
    ]
  },
  {
    path: '/login',
    component: AuthLayout,
    children: [
      {
        path: '',
        name: 'Login',
        component: () => import('@/views/auth/Login.vue'),
        meta: { title: '登录', public: true }
      }
    ]
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import('@/views/error/404.vue')
  }
]
```

---

## 4. 后端架构

### 4.1 技术栈
- **框架**：FastAPI 0.109+
- **ASGI服务器**：Uvicorn 0.27+
- **ORM**：SQLAlchemy 2.0+
- **数据库驱动**：PyMySQL 1.1+
- **缓存**：Redis 5.0+
- **认证**：python-jose 3.3+ + passlib 1.7+
- **数据验证**：Pydantic 2.5+
- **配置管理**：pydantic-settings 2.1+
- **任务调度**：APScheduler 3.10+
- **日志**：Loguru 0.7+

### 4.2 目录结构

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                  # FastAPI应用入口
│   ├── core/                    # 核心配置
│   │   ├── __init__.py
│   │   ├── config.py           # 配置管理
│   │   ├── database.py         # 数据库连接
│   │   ├── security.py         # 安全工具
│   │   ├── exceptions.py       # 异常定义
│   │   └── middleware.py       # 中间件
│   ├── api/                     # API层
│   │   ├── __init__.py
│   │   ├── deps.py             # 依赖注入
│   │   └── v1/                 # API版本1
│   │       ├── __init__.py
│   │       ├── auth.py         # 认证接口
│   │       ├── users.py        # 用户接口
│   │       ├── customers.py    # 客户接口
│   │       ├── services.py     # 服务接口
│   │       ├── opportunities.py # 销售机会接口
│   │       ├── surveys.py      # 满意度调查接口
│   │       ├── reports.py      # 报表接口
│   │       ├── files.py        # 文件接口
│   │       └── pool.py         # 公海池接口
│   ├── models/                  # 数据模型（SQLAlchemy）
│   │   ├── __init__.py
│   │   ├── base.py             # 基础模型
│   │   ├── user.py             # 用户模型
│   │   ├── customer.py         # 客户模型
│   │   ├── service.py          # 服务模型
│   │   ├── opportunity.py      # 销售机会模型
│   │   ├── survey.py           # 满意度调查模型
│   │   ├── file.py             # 文件模型
│   │   └── system.py           # 系统配置模型
│   ├── schemas/                 # 数据模式（Pydantic）
│   │   ├── __init__.py
│   │   ├── base.py             # 基础模式
│   │   ├── auth.py             # 认证模式
│   │   ├── user.py             # 用户模式
│   │   ├── customer.py         # 客户模式
│   │   ├── service.py          # 服务模式
│   │   ├── opportunity.py      # 销售机会模式
│   │   └── survey.py           # 满意度调查模式
│   ├── services/                # 业务逻辑层
│   │   ├── __init__.py
│   │   ├── base.py             # 基础服务
│   │   ├── auth_service.py     # 认证服务
│   │   ├── user_service.py     # 用户服务
│   │   ├── customer_service.py # 客户服务
│   │   ├── service_service.py  # 服务服务
│   │   ├── opportunity_service.py # 销售机会服务
│   │   └── report_service.py   # 报表服务
│   ├── crud/                    # 数据访问层
│   │   ├── __init__.py
│   │   ├── base.py             # 基础CRUD
│   │   ├── user.py             # 用户CRUD
│   │   ├── customer.py         # 客户CRUD
│   │   └── ...
│   ├── utils/                   # 工具函数
│   │   ├── __init__.py
│   │   ├── datetime.py         # 日期时间工具
│   │   ├── validators.py       # 验证工具
│   │   ├── decorators.py       # 装饰器
│   │   └── common.py           # 通用工具
│   └── tasks/                   # 定时任务
│       ├── __init__.py
│       └── scheduler.py        # 任务调度器
├── alembic/                     # 数据库迁移
│   ├── versions/
│   └── env.py
├── tests/                       # 测试
│   ├── __init__.py
│   ├── conftest.py
│   └── test_*.py
├── uploads/                     # 上传文件目录
├── logs/                        # 日志目录
├── requirements.txt             # 依赖配置
├── Dockerfile                   # Docker镜像
└── pytest.ini                 # Pytest配置
```

### 4.3 分层架构

```
┌─────────────────────────────────────────────────────────────┐
│                        API层（Presentation）                  │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  - 路由定义（Router）                                │   │
│  │  - 请求参数解析（Depends）                           │   │
│  │  - 响应格式封装                                      │   │
│  │  - 权限校验（OAuth2 + JWT）                          │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      业务逻辑层（Service）                    │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  - 业务规则处理                                      │   │
│  │  - 事务管理                                          │   │
│  │  - 数据校验                                          │   │
│  │  - 外部服务调用                                      │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      数据访问层（CRUD）                       │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  - 数据库操作封装                                    │   │
│  │  - 查询构建                                          │   │
│  │  - 分页处理                                          │   │
│  │  - 关联查询                                          │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      数据模型层（Model）                      │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  - SQLAlchemy模型定义                                │   │
│  │  - 表关系定义                                        │   │
│  │  - 字段约束                                          │   │
│  │  - 生命周期钩子                                      │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### 4.4 依赖注入设计

```python
# api/deps.py
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.core.security import verify_token
from app.crud.user import user_crud

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

def get_db() -> Generator:
    """数据库会话依赖"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def get_current_user(
    db: Session = Depends(get_db),
    token: str = Depends(oauth2_scheme)
) -> User:
    """获取当前用户依赖"""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无效的认证凭据",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = verify_token(token)
    if payload is None:
        raise credentials_exception
    user_id = payload.get("sub")
    if user_id is None:
        raise credentials_exception
    user = user_crud.get(db, id=int(user_id))
    if user is None:
        raise credentials_exception
    return user

async def get_current_active_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """获取当前活跃用户依赖"""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="用户已被禁用"
        )
    return current_user

def check_permission(permission: str):
    """权限检查依赖工厂"""
    async def permission_checker(
        current_user: User = Depends(get_current_active_user)
    ) -> User:
        if permission not in current_user.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="权限不足"
            )
        return current_user
    return permission_checker
```

---

## 5. 数据库架构

### 5.1 数据库选型
- **主数据库**：MySQL 8.0+
- **缓存数据库**：Redis 7.0+
- **连接池**：SQLAlchemy连接池

### 5.2 数据库设计原则
- **范式化设计**：遵循第三范式，减少数据冗余
- **索引优化**：查询字段建立索引，提高查询效率
- **软删除**：使用`is_deleted`字段实现软删除
- **审计字段**：所有表包含`created_at`、`updated_at`、`created_by`、`updated_by`
- **外键约束**：建立外键关系，保证数据完整性

### 5.3 分库分表策略
- **当前阶段**：单库单表，满足业务需求
- **未来扩展**：按业务域垂直拆分（客户库、服务库、销售库）

### 5.4 读写分离策略
- **当前阶段**：单实例部署
- **未来扩展**：主从复制，读操作走从库

---

## 6. 安全架构

### 6.1 认证授权
- **认证方式**：JWT Token（Access Token + Refresh Token）
- **授权方式**：RBAC（基于角色的访问控制）
- **Token存储**：前端存储在localStorage，后端存储在Redis

### 6.2 传输安全
- **HTTPS**：全站HTTPS加密传输
- **HSTS**：启用HTTP严格传输安全
- **CORS**：配置跨域访问策略

### 6.3 输入安全
- **参数校验**：Pydantic模型校验
- **SQL注入防护**：SQLAlchemy ORM，参数化查询
- **XSS防护**：输入过滤，输出转义
- **CSRF防护**：Token验证

### 6.4 数据安全
- **密码加密**：bcrypt算法
- **敏感数据脱敏**：手机号、身份证号脱敏显示
- **审计日志**：记录所有敏感操作

---

## 7. 部署架构

### 7.1 容器化部署
- **Docker**：应用容器化
- **Docker Compose**：多容器编排
- **镜像仓库**：阿里云ACR/腾讯云TCR

### 7.2 CI/CD流程
```
代码提交 → 自动化测试 → 构建镜像 → 推送仓库 → 部署上线
```

### 7.3 监控告警
- **应用监控**：Prometheus + Grafana
- **日志收集**：ELK Stack（Elasticsearch + Logstash + Kibana）
- **告警通知**：AlertManager + 钉钉/企业微信

---

## 8. 性能优化

### 8.1 前端优化
- **代码分割**：路由懒加载
- **资源压缩**：Gzip/Brotli压缩
- **缓存策略**：静态资源长期缓存
- **图片优化**：WebP格式，懒加载

### 8.2 后端优化
- **数据库优化**：索引优化，查询优化
- **缓存策略**：Redis缓存热点数据
- **异步处理**：Celery处理耗时任务
- **连接池**：数据库连接池复用

### 8.3 网络优化
- **CDN加速**：静态资源CDN分发
- **HTTP/2**：启用HTTP/2协议
- **Keep-Alive**：长连接复用

---

## 9. 扩展性设计

### 9.1 水平扩展
- **无状态设计**：应用层无状态，支持水平扩展
- **负载均衡**：Nginx负载均衡
- **Session共享**：Redis存储Session

### 9.2 垂直扩展
- **模块化设计**：业务模块解耦
- **微服务拆分**：未来可拆分为微服务

---

## 10. 缓存架构设计（方案C）

### 10.1 缓存架构概述

采用**混合缓存策略**，结合数据库视图、Redis缓存和触发器机制，实现服务进度的高效查询。

```
┌─────────────────────────────────────────────────────────────┐
│                        缓存架构图                            │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐   │
│  │   前端请求   │───▶│   API网关   │───▶│  缓存检查   │   │
│  └─────────────┘    └─────────────┘    └──────┬──────┘   │
│                                                │          │
│                           ┌────────────────────┘          │
│                           ▼                               │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐   │
│  │  Redis缓存  │◀───│  缓存服务层  │◀───│  数据库视图  │   │
│  │             │    │             │    │  (v_service  │   │
│  │ • 进度详情  │    │ • 查询优化  │    │   _progress) │   │
│  │ • 列表数据  │    │ • 缓存管理  │    │             │   │
│  │ • 动态字段  │    │ • 失效处理  │    │             │   │
│  └─────────────┘    └─────────────┘    └─────────────┘   │
│         ▲                                            │    │
│         │                                            │    │
│         └────────────────────────────────────────────┘    │
│                          触发器同步                        │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐   │
│  │  services   │───▶│   触发器    │───▶│ cache_inval │   │
│  │   主表      │    │             │    │ idation_log │   │
│  └─────────────┘    └─────────────┘    └─────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### 10.2 缓存分层策略

| 层级 | 技术 | 用途 | 过期时间 |
|------|------|------|----------|
| L1 | 数据库视图 | 复杂查询逻辑封装 | 无（实时） |
| L2 | Redis | 热点数据缓存 | 10-60分钟 |
| L3 | 应用内存 | 极热数据（可选） | 5分钟 |

### 10.3 缓存更新策略

#### 10.3.1 主动失效（推荐）
```python
# 数据变更时，主动清除缓存
async def update_service(service_id: int, data: dict):
    # 1. 更新数据库
    await db.execute("UPDATE services SET ... WHERE id = :id", {"id": service_id})
    
    # 2. 清除缓存
    await redis.delete(f"service:progress:{service_id}")
    await redis.delete(f"service:list:*")
    
    # 3. 记录缓存失效日志
    await db.execute(
        "INSERT INTO cache_invalidation_log ...",
        {"entity_type": "service", "entity_id": service_id}
    )
```

#### 10.3.2 被动刷新
```python
# 缓存未命中时，从数据库加载
async def get_service_progress(service_id: int):
    cache_key = f"service:progress:{service_id}"
    
    # 1. 尝试从缓存获取
    cached = await redis.get(cache_key)
    if cached:
        return json.loads(cached)
    
    # 2. 缓存未命中，查询数据库视图
    result = await db.execute(
        "SELECT * FROM v_service_progress WHERE service_id = :id",
        {"id": service_id}
    )
    data = result.fetchone()
    
    # 3. 写入缓存
    await redis.setex(cache_key, 3600, json.dumps(data))
    
    return data
```

#### 10.3.3 定时刷新
```python
# 定时任务：刷新缓存
@celery.task
def refresh_service_cache():
    # 刷新活跃服务的缓存
    services = db.execute("SELECT id FROM services WHERE status = 'processing'")
    for service in services:
        data = get_service_progress_from_db(service.id)
        redis.setex(f"service:progress:{service.id}", 3600, json.dumps(data))
```

### 10.4 缓存一致性保障

#### 10.4.1 数据库触发器
```sql
-- 服务表触发器
CREATE TRIGGER trg_service_update_cache
AFTER UPDATE ON services
FOR EACH ROW
BEGIN
    IF OLD.status != NEW.status OR OLD.progress != NEW.progress THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason)
        VALUES ('service', NEW.id, 'update', '服务状态/进度变更');
    END IF;
END;
```

#### 10.4.2 消息队列（可选）
```python
# 使用Redis Pub/Sub或RabbitMQ
async def publish_cache_invalidation(entity_type: str, entity_id: int):
    await redis.publish("cache:invalidation", json.dumps({
        "entity_type": entity_type,
        "entity_id": entity_id,
        "timestamp": datetime.now().isoformat()
    }))
```

### 10.5 缓存Key设计规范

```
# 服务进度详情
service:progress:{service_id}

# 服务列表（按条件哈希）
service:list:{md5(query_params)}

# 客户进度汇总
customer:progress:{customer_id}

# 动态字段值
dynamic:field:{entity_type}:{entity_id}:{field_code}

# 统计报表数据
report:{report_type}:{date_range}:{hash}
```

### 10.6 性能指标

| 指标 | 目标值 | 测量方法 |
|------|--------|----------|
| 缓存命中率 | >80% | Redis监控 |
| 缓存查询时间 | <10ms | 应用日志 |
| 数据库查询时间 | <100ms | 慢查询日志 |
| 缓存同步延迟 | <1s | 触发器日志 |

---

## 11. 附录

### 10.1 技术选型对比

| 技术 | 选型 | 备选 | 选型理由 |
|------|------|------|----------|
| 前端框架 | Vue 3 | React | 学习曲线低，文档完善 |
| UI组件库 | Element Plus | Ant Design Vue | 企业级组件，生态丰富 |
| 后端框架 | FastAPI | Django | 高性能，异步支持 |
| 数据库 | MySQL | PostgreSQL | 团队熟悉，生态成熟 |
| 缓存 | Redis | Memcached | 功能丰富，支持持久化 |

### 10.2 参考文档
- [spec.md](./spec.md)
- [db-schema.md](./db-schema.md)
- [api-spec.md](./api-spec.md)

### 10.3 变更记录
| 版本 | 日期 | 变更内容 | 变更人 |
|------|------|----------|--------|
| v1.0.0 | 2026-04-11 | 初始版本 | - |
| v1.1.0 | 2026-04-11 | 添加缓存架构设计（方案C） | - |

---

**本文档已冻结，任何变更需经过变更控制流程。**