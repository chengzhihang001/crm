# 法律服务 CRM 系统 - 快速启动指南

> 版本：v1.1.0  
> 更新日期：2026-04-02

---

## 🚀 快速开始

### 1. 安装依赖

```bash
# 进入前端目录
cd D:\traeproject\COPAWPROJECT\crm\frontend

# 安装所有依赖（包括新增的导出功能依赖）
npm install
```

### 2. 配置环境变量

复制环境变量文件：
```bash
cd ..
copy .env.example .env
```

编辑 `.env` 文件，配置数据库和 API 地址：
```env
# 数据库配置
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_password
DB_NAME=legal_crm

# Redis 配置
REDIS_HOST=localhost
REDIS_PORT=6379

# API 配置
API_BASE_URL=http://localhost:8000

# JWT 配置
JWT_SECRET=your_jwt_secret_key
JWT_EXPIRES_IN=24h
```

### 3. 初始化数据库

```bash
# 进入数据库目录
cd database

# 执行初始化脚本
mysql -u root -p < init.sql
```

### 4. 启动后端服务

```bash
# 进入后端目录
cd backend

# 创建虚拟环境
python -m venv venv

# 激活虚拟环境
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 启动服务
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 5. 启动前端服务

```bash
# 进入前端目录
cd frontend

# 启动开发服务器
npm run dev
```

访问 http://localhost:3000 即可看到系统。

---

## 📦 新增功能（v1.1.0）

### 🔐 安全增强
- ✅ 完整的输入验证系统
- ✅ XSS 防护
- ✅ SQL 注入检测
- ✅ API 参数清理

### 🎨 UI/UX 优化
- ✅ 搜索和筛选功能
- ✅ 批量操作
- ✅ 删除确认
- ✅ 键盘快捷键

### 📱 响应式设计
- ✅ 5 种屏幕尺寸适配
- ✅ 移动端优化
- ✅ 触摸设备优化
- ✅ 深色模式支持

### 📊 数据导出
- ✅ Excel 导出
- ✅ CSV 导出
- ✅ PDF 导出

---

## 🧪 默认账号

| 用户名 | 密码 | 角色 |
|--------|------|------|
| admin | admin123 | 管理员 |

---

## 📖 完整文档

- [优化报告](./OPTIMIZATION_REPORT.md) - 详细的优化说明
- [API 文档](http://localhost:8000/api/docs) - Swagger UI
- [用户手册](./docs/user-manual.md) - 用户使用指南

---

## ⚠️ 注意事项

### 安全
1. **生产环境必须修改默认密码**
2. **JWT_SECRET 必须使用强随机字符串**
3. **数据库密码不要使用默认值**
4. **启用 HTTPS**

### 性能
1. **大数据量时启用虚拟滚动**
2. **导出大量数据时使用后台任务**
3. **配置 Redis 缓存**
4. **启用 Gzip 压缩**

### 部署
1. **使用 Docker 部署推荐**
2. **配置 Nginx 反向代理**
3. **设置日志轮转**
4. **配置监控告警**

---

## 🛠️ 常见问题

### 1. 前端启动失败

**问题：** `npm run dev` 报错

**解决：**
```bash
# 清理 node_modules
rm -rf node_modules package-lock.json

# 重新安装
npm install

# 再次启动
npm run dev
```

### 2. 后端连接数据库失败

**问题：** `Can't connect to MySQL server`

**解决：**
1. 检查 MySQL 服务是否启动
2. 检查 `.env` 文件中的数据库配置
3. 确认数据库已创建并执行了初始化脚本

### 3. 导出功能报错

**问题：** `Cannot find module 'exceljs'`

**解决：**
```bash
cd frontend
npm install exceljs pdfmake @element-plus/icons-vue
```

### 4. 响应式样式不生效

**问题：** 移动端显示异常

**解决：**
1. 确认 `main.js` 中引入了 `responsive.css`
2. 清除浏览器缓存
3. 检查浏览器开发者工具中的媒体查询

---

## 📞 技术支持

如有问题，请联系：
- 项目地址：`D:\traeproject\COPAWPROJECT\crm`
- 技术文档：`./docs/`
- 问题反馈：创建 Issue

---

**祝使用愉快！** 🎉
