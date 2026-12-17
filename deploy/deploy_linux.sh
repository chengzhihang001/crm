#!/usr/bin/env bash
# 众普企服 CRM —— Linux 一键部署脚本（Ubuntu 22.04 / Debian 12 已在仓库根目录执行）
# 用法：sudo bash deploy/deploy_linux.sh
# 可用环境变量覆盖：DB_NAME DB_USER DB_PASS DB_HOST DB_PORT DOMAIN FORCE_BUILD
# 说明：脚本在仓库根目录执行；会在仓库目录内建 .venv / frontend/dist / backend/.env（如不存在）。
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_USER="${APP_USER:-www-data}"
DOMAIN="${DOMAIN:-_}"
DB_NAME="${DB_NAME:-legal_crm}"
DB_USER="${DB_USER:-crm_user}"
DB_PASS="${DB_PASS:-please-change-db-pass}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-3306}"
FORCE_BUILD="${FORCE_BUILD:-0}"

echo "== CRM 部署目录：$REPO_DIR"

# ---------- 1. 依赖检查 ----------
command -v python3 >/dev/null || { echo "缺少 python3，请先安装 python3.11+"; exit 1; }
command -v mysql   >/dev/null || { echo "缺少 mysql 客户端/服务，请先安装 mysql-server 8.0+"; exit 1; }
command -v node    >/dev/null || { echo "缺少 node/npm，请先安装 Node.js 18+（或本地构建后上传 frontend/dist）"; exit 1; }
command -v nginx   >/dev/null || { echo "缺少 nginx，请先安装"; exit 1; }
python3 -c 'import venv' 2>/dev/null || { echo "缺少 python3-venv，请先 apt install python3-venv"; exit 1; }

# ---------- 2. 数据库准备 ----------
echo "== [1/6] 准备数据库 $DB_NAME / 用户 $DB_USER"
sudo mysql <<SQL
CREATE DATABASE IF NOT EXISTS \`${DB_NAME}\` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';
CREATE USER IF NOT EXISTS '${DB_USER}'@'127.0.0.1' IDENTIFIED BY '${DB_PASS}';
ALTER USER '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';
ALTER USER '${DB_USER}'@'127.0.0.1' IDENTIFIED BY '${DB_PASS}';
GRANT ALL PRIVILEGES ON \`${DB_NAME}\`.* TO '${DB_USER}'@'localhost';
GRANT ALL PRIVILEGES ON \`${DB_NAME}\`.* TO '${DB_USER}'@'127.0.0.1';
FLUSH PRIVILEGES;
SQL

# ---------- 3. 后端虚拟环境 + 配置 ----------
echo "== [2/6] 后端依赖与 .env"
cd "$REPO_DIR/backend"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
./.venv/bin/pip install -q --upgrade pip
./.venv/bin/pip install -q -r requirements.txt

if [ ! -f .env ]; then
  SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  cat > .env <<EOF
DATABASE_URL=mysql+pymysql://${DB_USER}:${DB_PASS}@${DB_HOST}:${DB_PORT}/${DB_NAME}?charset=utf8mb4
SECRET_KEY=${SECRET_KEY}
DEBUG=False
EOF
  echo "已生成 backend/.env（随机 SECRET_KEY）"
else
  echo "backend/.env 已存在，保留原配置"
fi
mkdir -p _runtime/uploads

# 若库为空（无 users 表），初始化表结构与种子数据
HAS_TABLE="$(sudo mysql -N -B -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='${DB_NAME}' AND table_name='users';")"
if [ "${HAS_TABLE:-0}" = "0" ]; then
  echo "== [3/6] 空库初始化：建表 + 种子 + 默认账号"
  ./.venv/bin/python scripts/migrate_customer_system.py
  ./.venv/bin/python scripts/init_db.py
else
  echo "== [3/6] 数据库已有表，跳过初始化（保留现有数据）"
  # 幂等补列/补种子，安全可重复执行
  ./.venv/bin/python scripts/migrate_customer_system.py --check || ./.venv/bin/python scripts/migrate_customer_system.py
fi

# ---------- 4. 前端构建 ----------
echo "== [4/6] 前端构建"
cd "$REPO_DIR/frontend"
if [ ! -d node_modules ]; then npm ci; fi
if [ "$FORCE_BUILD" = "1" ] || [ ! -f dist/index.html ]; then
  npm run build
else
  echo "frontend/dist 已存在，跳过构建（FORCE_BUILD=1 可强制重建）"
fi

# ---------- 5. systemd 后端服务 ----------
echo "== [5/6] 注册 systemd 服务 crm-backend"
sudo chown -R "${APP_USER}:${APP_USER}" "$REPO_DIR/backend/_runtime"
sudo sed "s#/opt/crm#${REPO_DIR}#g" "$REPO_DIR/deploy/crm-backend.service" > /etc/systemd/system/crm-backend.service
sudo systemctl daemon-reload
sudo systemctl enable crm-backend >/dev/null
sudo systemctl restart crm-backend

# ---------- 6. Nginx ----------
echo "== [6/6] 安装 Nginx 配置"
sudo sed -e "s#/opt/crm#${REPO_DIR}#g" -e "s#server_name _;#server_name ${DOMAIN};#" \
  "$REPO_DIR/deploy/nginx/nginx.conf" > /etc/nginx/nginx.conf
sudo nginx -t
sudo systemctl enable nginx >/dev/null
sudo systemctl reload nginx || sudo systemctl restart nginx

sleep 2
echo "== 健康检查："
curl -fsS "http://127.0.0.1:8008/health" || { echo "后端未就绪，请看：journalctl -u crm-backend -n 100 --no-pager"; exit 1; }
echo
echo "部署完成：访问 http://${DOMAIN/_/服务器IP}/  （默认账号 admin / admin123，请立即修改密码）"
