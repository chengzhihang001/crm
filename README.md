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
