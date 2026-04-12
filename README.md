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