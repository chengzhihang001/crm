# AI 开发约定（AGENTS.md）

本仓库是唯一开发仓库，后续所有开发都在这里进行。

## 目录职责

- `backend/`：CRM 服务端（FastAPI + SQLAlchemy + MySQL，端口 8008，MySQL 端口 3307）
- `frontend/`：CRM 网页端（Vue 3 + Element Plus + Vite，端口 3030）
- `workbench/`：迁入的桌面工作台客户端（Python + pywebview + 原生 HTML，`storage.mode=crm` 读写本仓库后端数据库）

## 历史边界（重要）

- 旧工作台目录 `D:\日志自动化系统` 已冻结在 **v1.12.11（提交 `e342d4a`，标签 `v1.12.11-frozen`，Gitee `cheng1980/log-automation-system`）**，只读参考，不再修改、提交或推送。
- 该目录里不含 CRM 内容（无 `storage` 配置、无切库、无行色落库、无 `test_crm_bridge.py`）。CRM 相关从 v1.12.12/v1.12.13 起只存在于本仓库 `workbench/`。
- 提到“工作台”默认指本仓库 `workbench/`；提到“旧工作台/冻结仓”才指 `D:\日志自动化系统`。

## 动工前核对

1. 确认工作目录在 `D:\traeproject\COPAWPROJECT\CRM`（或 `backend`/`frontend`/`workbench` 子目录）。
2. 确认 git remote 为 GitHub `chengzhihang001/crm`；不要往 Gitee 旧仓提交。
3. 改动 `workbench/` 后跑测试：`cd workbench && python -m pytest tests/test_core.py tests/test_ui_polish.py tests/test_crm_bridge.py tests/test_court_accounts.py -q`。
4. 可选：`cd workbench && python -m pytest tests -q` 全量回归。
