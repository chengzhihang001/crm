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
python test_api.py                   # 旧接口回归
python scripts/ui_smoke.py           # Playwright 全页面冒烟（需前后端已启动）
python scripts/ui_interact_smoke.py  # Playwright 关键弹窗/页签交互冒烟
```
