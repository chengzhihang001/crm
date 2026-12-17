> ⚠️ 本文为早期模板文档（端口 8000 / Redis / Docker 等描述已过时）。现行部署方式、脚本与排障请看 [`docs/部署上线指南.md`](部署上线指南.md)。

# 法律服务 CRM 系统 - 部署指南

## 📋 部署前准备

### 系统要求

| 组件 | 最低配置 | 推荐配置 |
|------|----------|----------|
| CPU | 2 核 | 4 核 |
| 内存 | 4GB | 8GB |
| 硬盘 | 20GB | 50GB SSD |
| 操作系统 | Windows/Linux/macOS | Linux (Ubuntu 20.04+) |

### 软件要求

- Python 3.11+
- Node.js 18+
- MySQL 8.0+
- Redis 7.0+
- Docker 20+ (可选)

---

## 🚀 部署方式

### 方式一：Docker Compose 部署（推荐）

#### 1. 克隆项目

```bash
git clone <project-repo>
cd legal-crm-system
```

#### 2. 配置环境变量

```bash
cp .env.example .env
vim .env
```

修改以下配置：
```bash
SECRET_KEY=your-random-secret-key-here
MYSQL_ROOT_PASSWORD=your-mysql-root-password
MYSQL_PASSWORD=your-mysql-password
```

#### 3. 启动服务

```bash
docker-compose up -d
```

#### 4. 验证部署

```bash
# 查看所有服务状态
docker-compose ps

# 查看日志
docker-compose logs -f

# 测试后端 API
curl http://localhost:8000/health

# 测试前端
curl http://localhost:80/
```

#### 5. 访问系统

- 前端：http://localhost/
- 后端 API：http://localhost/api/
- API 文档：http://localhost/api/docs

---

### 方式二：手动部署

#### 1. 部署数据库

```bash
# 安装 MySQL
# Ubuntu: sudo apt-get install mysql-server-8.0
# CentOS: sudo yum install mysql-server

# 创建数据库和用户
mysql -u root -p < database/init.sql

# 验证
mysql -u legal_crm_user -p legal_crm
```

#### 2. 部署 Redis

```bash
# Ubuntu/Debian
sudo apt-get install redis-server

# CentOS
sudo yum install redis

# 启动
sudo systemctl start redis
sudo systemctl enable redis
```

#### 3. 部署后端

```bash
cd backend

# 创建虚拟环境
python3 -m venv venv
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp ../.env.example .env
vim .env

# 启动服务（开发环境）
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 启动服务（生产环境）
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

#### 4. 部署前端

```bash
cd frontend

# 安装依赖
npm install

# 构建生产版本
npm run build

# 配置 Nginx
sudo cp ../deploy/nginx/nginx.conf /etc/nginx/nginx.conf
sudo nginx -t
sudo systemctl restart nginx
```

---

## 🔧 Nginx 配置

### 1. 安装 Nginx

```bash
# Ubuntu/Debian
sudo apt-get install nginx

# CentOS
sudo yum install nginx
```

### 2. 配置 Nginx

```bash
sudo vim /etc/nginx/sites-available/legal-crm
```

配置内容参考 `deploy/nginx/nginx.conf`

### 3. 启用站点

```bash
sudo ln -s /etc/nginx/sites-available/legal-crm /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

---

## 🔐 HTTPS 配置（生产环境）

### 1. 申请 SSL 证书

使用 Let's Encrypt 免费证书：

```bash
sudo apt-get install certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.com
```

### 2. 自动续期

```bash
# 添加定时任务
sudo crontab -e

# 添加以下内容（每月 1 号凌晨 2 点续期）
0 2 1 * * certbot renew --quiet
```

---

## 📊 监控与日志

### 1. 查看应用日志

```bash
# 后端日志
tail -f backend/logs/app.log

# Nginx 日志
tail -f /var/log/nginx/access.log
tail -f /var/log/nginx/error.log

# Docker 日志
docker-compose logs -f backend
```

### 2. 数据库监控

```sql
-- 查看连接数
SHOW STATUS LIKE 'Threads_connected';

-- 查看慢查询
SHOW VARIABLES LIKE 'slow_query_log';
```

### 3. Redis 监控

```bash
# 连接 Redis
redis-cli

# 查看信息
INFO

# 监控命令
MONITOR
```

---

## 🔄 备份策略

### 1. 数据库备份

```bash
#!/bin/bash
# backup.sh

BACKUP_DIR="/backup/mysql"
DATE=$(date +%Y%m%d_%H%M%S)
mysqldump -u legal_crm_user -p legal_crm > $BACKUP_DIR/legal_crm_$DATE.sql

# 删除 30 天前的备份
find $BACKUP_DIR -name "*.sql" -mtime +30 -delete
```

### 2. 文件备份

```bash
# 备份上传文件
tar -czf /backup/uploads_$(date +%Y%m%d).tar.gz ./uploads
```

### 3. 定时备份

```bash
# 添加 crontab
crontab -e

# 每天凌晨 2 点备份
0 2 * * * /path/to/backup.sh
```

---

## 🚨 故障排查

### 后端无法启动

```bash
# 检查端口占用
netstat -tlnp | grep 8000

# 检查 Python 依赖
pip check

# 查看日志
tail -f backend/logs/app.log
```

### 前端无法访问

```bash
# 检查 Nginx 配置
nginx -t

# 检查 Nginx 状态
systemctl status nginx

# 查看 Nginx 日志
tail -f /var/log/nginx/error.log
```

### 数据库连接失败

```bash
# 检查 MySQL 状态
systemctl status mysql

# 检查连接
mysql -u legal_crm_user -p legal_crm -h localhost

# 查看 MySQL 日志
tail -f /var/log/mysql/error.log
```

---

## 📈 性能优化

### 1. 数据库优化

```sql
-- 添加索引
CREATE INDEX idx_customer_phone ON customers(contact_phone);
CREATE INDEX idx_customer_status ON customers(status);

-- 分析表
ANALYZE TABLE customers;

-- 优化表
OPTIMIZE TABLE customers;
```

### 2. Redis 缓存

```python
# 缓存热点数据
from redis import Redis
redis_client = Redis(host='localhost', port=6379)

# 设置缓存
redis_client.setex('customer:123', 3600, customer_json)

# 获取缓存
customer_json = redis_client.get('customer:123')
```

### 3. Nginx 优化

```nginx
# 开启 Gzip 压缩
gzip on;
gzip_types text/plain application/json application/javascript;

# 浏览器缓存
location ~* \.(jpg|jpeg|png|gif|ico|css|js)$ {
    expires 30d;
    add_header Cache-Control "public, immutable";
}
```

---

## 📞 技术支持

如遇到部署问题，请查看：

1. 应用日志
2. Nginx 日志
3. MySQL 日志
4. Redis 日志

或联系技术支持团队。

---

**版本**: v1.0.0  
**更新日期**: 2026-04-02
