# 法律服务 CRM 系统

## 项目结构

```
CRM/
├── backend/                 # 后端项目
│   ├── app/
│   │   ├── api/v1/         # API路由
│   │   ├── core/           # 核心配置
│   │   ├── models/         # 数据模型
│   │   ├── schemas/        # Pydantic模型
│   │   └── main.py         # 主入口
│   └── requirements.txt    # 依赖配置
├── frontend/               # 前端项目
│   ├── src/
│   │   ├── api/            # API接口
│   │   ├── components/     # 公共组件
│   │   ├── router/         # 路由配置
│   │   ├── stores/         # Pinia状态管理
│   │   ├── utils/          # 工具函数
│   │   └── views/          # 页面视图
│   ├── package.json        # 依赖配置
│   └── vite.config.js      # Vite配置
└── docker-compose.yml      # Docker配置
```

## 部署上线

- **Windows 本机/内网体验**：双击根目录 `启动CRM.bat`（自动拉起 MySQL 3307 + 后端 8008 + 前端 3030），打开 http://127.0.0.1:3030 ，账号 `admin / admin123`。
- **Linux 服务器正式部署**：`sudo DB_PASS='强密码' DOMAIN='crm.你的域名' bash deploy/deploy_linux.sh`（Nginx + systemd + MySQL8，同域反代 `/api/`、`/uploads/`）。
- 完整步骤（含已有数据迁移、升级、备份、安全清单、排障）：见 [`docs/部署上线指南.md`](docs/部署上线指南.md)。
- 仓库根 `docker-compose.yml`、`deploy/docker/*` 是早期模板，未维护，请勿直接使用。

## 快速开始

### 后端启动

```bash
cd backend
pip install -r requirements.txt
python -m app.main
```

后端服务运行在 http://localhost:8008

### 前端启动

```bash
cd frontend
npm install
npm run dev
```

前端服务运行在 http://localhost:3030

## 技术栈

- **后端**: FastAPI + SQLAlchemy + MySQL + Redis
- **前端**: Vue 3 + Element Plus + Pinia + Vite
- **部署**: Docker + Nginx
## 仓库边界（2026-12-15 起）

- 本仓库（`D:/traeproject/COPAWPROJECT/CRM`）是唯一开发仓库：`backend/` 服务端、`frontend/` 网页端、`workbench/` 桌面工作台客户端。
- 原工作台目录 `D:/日志自动化系统` 已冻结在 v1.12.11（`e342d4a`，标签 `v1.12.11-frozen`），只读参考，不再修改或推送；其 CRM 相关改动（v1.12.12/v1.12.13）只存在于本仓库 `workbench/`。
- AI 协作约定见根目录 `AGENTS.md`。

## 主表定稿功能（2026-12 已落地）

在后端 56 张表基础上补齐了全部业务 API 与前端页面：

| 模块 | 后端路由 | 前端页面 | 说明 |
| --- | --- | --- | --- |
| 基础数据 | `/api/v1/basedata/*` | 基础数据（系统管理下） | 部门/主体/合作方/法院/渠道/业务线/字典、公海规则、自动编号前缀、统一下拉 options |
| 客户扩展 | `/api/v1/customers/{id}/contacts\|aliases\|collaborators\|overview\|release\|assign\|change-owner` | 客户详情（360） | 强制查重（归一化名称/别名/手机号）、联系人、别名、协作人、流转日志、统一附件 |
| 公海划转 | `/api/v1/pool/*` | 可划转名单 | 沉睡客户名单、划转申请/审批（超时升级）、认领保护期 |
| 服务单 | `/api/v1/services/{id}/members\|stages\|profit\|extra` | 服务单详情 | 节点快照、完成校验（附件/必填字段）、重开日志、周期任务生成、参与人、毛利核算 |
| 收款核销 | `/api/v1/payments/record\|refund\|{id}/allocations\|plans/*` | 收款管理 | 收退款登记（退款负数冲销并挂原单）、多对象核销、回款计划自动汇总 |
| 财务 | `/api/v1/finance/*` | 财务管理 | 对外付款、费用（自动发起审批）、财务汇总与按服务单毛利 |
| 审批 | `/api/v1/approvals/*` | 审批中心 | 审批规则（金额/类型条件、超时升级）、待我审批/我提交的、通过/驳回/撤销 |
| 通知提醒 | `/api/v1/notifications\|reminders\|comments` | 通知与待办 | 站内通知、统一提醒待办、评论反馈收件箱（逾期自动标记） |
| 介绍人积分提成 | `/api/v1/referrals/*` | 介绍人与提成 / 介绍人门户 | 介绍关系（分成≤100%）、等级积分规则与流水、提成规则优先级匹配、收款计提/退款冲回、确认→结算→作废 |
| 导入中心 | `/api/v1/imports/*` | 导入中心 | 批次原始留存 raw_json、字段映射执行、重复客户并入别名跳过、异常清单 |
| 附件 | `/api/v1/attachments/*` | 客户/服务单/案件详情 | 统一附件上传（`backend/_runtime/uploads`，`/uploads` 静态访问） |
| 旧案件迁移 | `backend/scripts/migrate_old_cases.py` | 案件进度 / 案件详情 | 1531 案件 → 857 客户 + 1531 法律模板服务单 + 当事人/法院回填，异常清单输出 `_runtime/backups/` |

### 自测

```bash
cd backend
python test_full.py                  # 101 项全量接口自测（自动清理测试数据）
python test_authz.py                 # 55 项权限/数据范围/授权闭环
python test_scope_export.py          # 67 项按 ID 越权拦截（403）与客户/收款 xlsx 导出
python test_api.py                   # 旧接口回归
python scripts/ui_smoke.py           # Playwright 全页面冒烟（需前后端已启动）
python scripts/ui_interact_smoke.py  # Playwright 关键弹窗/页签交互冒烟
python scripts/ui_authz_smoke.py     # Playwright 菜单裁剪/越权路由/授权弹窗冒烟
```

### 鉴权与权限（2026-12-17 补齐）

- **认证**：JWT 登录（access/refresh 双令牌）、密码 bcrypt、禁用用户拦截、`/auth/me` 返回角色与权限点（`permissions`：超级管理员为 `null` 表示不受限，其余为权限点数组）、修改密码。
- **接口级权限**：全部业务路由挂 `perm_guard(module)`：`GET → module:view`，写操作 `→ module:write`；模块：`customer / case / service / opportunity / payment / finance / approval / referral / import / notification / report / basedata / system_user / system_role / system_log / system_backup / system_field`。支持 `module:*`、`*` 通配。`/basedata/options` 与 `/reports/dashboard`、字段定义查看对所有登录用户开放（页面下拉与首页统计按数据范围返回）。
- **默认拒绝**：非超级管理员按角色权限点并集放行；角色未配置权限点 = 无任何权限；权限修改实时生效。
- **数据范围**：`apply_data_scope` / `scope_user_ids` 按 `roles.data_scope`（`self / dept / all`）过滤：客户与公海、案件、服务单、销售机会、收款（对账金额同口径）、对外付款/费用、首页看板统计。
- **角色与用户管理**：角色支持编码（留空自动生成）、数据范围、权限点树（按模块查看/管理）；用户支持多角色、所属部门、账号类型（员工/介绍人）、关联合作方、企微 UserID；`system_field` 写接口仍仅管理员。
- **前端**：菜单按 `can()` 权限点裁剪；路由守卫校验 token + 拉取用户 + `meta.perm` 越权跳回首页并提示；介绍人账号仅可进介绍人门户；新增个人中心、修改密码弹窗；下拉用户选项改用 `/basedata/options` 避免越权请求。
- **自测**：`backend/test_authz.py`（55 项，权限/数据范围/角色用户授权闭环）、`backend/scripts/ui_authz_smoke.py`（角色权限弹窗、用户授权弹窗、个人中心、改密、销售菜单裁剪、越权路由拦截、授权页面零报错）。

### 按 ID 越权拦截（行级数据范围）与 Excel 导出（2026-12-18 补齐）

- **行级越权校验**：`app/api/common.py` 提供 `entity_in_scope / ensure_in_scope / check_scope_by_uid / resolve_scoped_target`。凡按 ID 读写的单条接口（详情、修改、删除、状态流转、子资源列表）在拿到对象后一律校验是否落在当前用户 `data_scope` 内，越权返回 `403 无权访问该XX（不在您的数据范围内）`，对象不存在仍返回 404。
- **覆盖范围**：客户（含 360 概览、联系人、别名、协作人、流转日志、释放/指派/改负责人/划转申请）、服务单（进度、节点、参与人、毛利）、收款（详情、核销明细、退款、回款计划）、跟进记录、附件、评论、销售机会/合同、对外付款、费用、案件与当事人；收款登记会校验客户及每条核销对象，核销/删除明细同样受控。
- **列表口径一致**：跟进、划转申请、回款计划、案件网格、收款提醒等列表接口统一按行级范围过滤，与详情拦截互补。
- **真实导出**：`GET /api/v1/customers/export`、`GET /api/v1/payments/export` 由 openpyxl 生成 xlsx（表头加粗底色、冻结首行、列宽自适应，中文文件名 `客户列表_YYYYMMDD_HHMMSS.xlsx`），筛选参数与列表一致、始终套用数据范围；列表与导出的收款关键词同时匹配单号/流水号/备注/发票号/客户名称。前端客户管理、收款管理（含旧收款列表）的「导出」按钮已接真实下载，返回 JSON 错误时自动提示。
- **自测**：`backend/test_scope_export.py` 67 项（37 条越权请求 403、本人数据正常读写、导出格式/文件名/表头/筛选/数据范围）。
