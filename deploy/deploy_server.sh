#!/usr/bin/env bash
# =====================================================================
# 法律服务 CRM v1.4.1 —— Linux 服务器一键部署脚本
#
# 用法（在部署包根目录执行）：
#   sudo bash deploy/deploy_server.sh
#
# 常用自定义参数（环境变量）：
#   DOMAIN=crm.example.com      站点域名或服务器 IP（默认 _ 表示任意）
#   DB_PASS='强密码'            业务数据库账号密码（不填自动随机生成）
#   ADMIN_PASS='初始管理员密码'  设置后自动替换默认 admin123
#   DB_HOST=127.0.0.1           使用外部数据库时改这里（此时跳过本地建库）
#   DB_PORT=3306
#   SKIP_APT=1                  已装好系统依赖时跳过 apt/dnf 安装
#   ENABLE_HTTPS=1              有域名时自动申请 Let's Encrypt 证书
#
# 说明：脚本只新增 nginx 站点配置，不会覆盖 /etc/nginx/nginx.conf 主配置。
# =====================================================================
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DOMAIN="${DOMAIN:-_}"
DB_NAME="${DB_NAME:-legal_crm}"
DB_USER="${DB_USER:-crm_user}"
DB_PASS="${DB_PASS:-}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-3306}"
ADMIN_PASS="${ADMIN_PASS:-}"
SKIP_APT="${SKIP_APT:-0}"
ENABLE_HTTPS="${ENABLE_HTTPS:-0}"
TIMEZONE="${TIMEZONE:-Asia/Shanghai}"
SERVER_PORT="${SERVER_PORT:-8008}"

log() { echo -e "\n\033[1;32m==> $*\033[0m"; }
die() { echo -e "\n\033[1;31m[错误] $*\033[0m" >&2; exit 1; }

# ---------- 0. 前置检查 ----------
[ "$(id -u)" -eq 0 ] || die "请使用 root 执行：sudo bash deploy/deploy_server.sh"
[ -f "$REPO_DIR/backend/requirements.txt" ] || die "未找到 backend/requirements.txt，请在部署包根目录执行本脚本"
[ -f "$REPO_DIR/frontend/dist/index.html" ] || die "缺少已构建的前端 frontend/dist，请使用完整部署包"

# 识别系统与运行用户
if command -v apt-get >/dev/null 2>&1; then
    PKG_MGR="apt"
    APP_USER="${APP_USER:-www-data}"
elif command -v dnf >/dev/null 2>&1; then
    PKG_MGR="dnf"
    APP_USER="${APP_USER:-nginx}"
else
    die "仅支持 apt（Ubuntu/Debian）或 dnf（Rocky/Alma/CentOS Stream）系统"
fi

# 数据库密码未提供时自动生成强随机密码
if [ -z "$DB_PASS" ]; then
    DB_PASS="$(head -c 24 /dev/urandom | base64 | tr -d '/+=' | head -c 24)"
    log "未指定 DB_PASS，已自动生成数据库密码（稍后可从 backend/.env 查看）"
fi

# ---------- 1. 系统依赖 ----------
if [ "$SKIP_APT" != "1" ]; then
    log "[1/8] 安装系统依赖（python3-venv、nginx、mysql 客户端）"
    if [ "$PKG_MGR" = "apt" ]; then
        export DEBIAN_FRONTEND=noninteractive
        apt-get update -qq
        apt-get install -y -qq python3 python3-venv python3-pip nginx mysql-client curl unzip
    else
        dnf install -y -q python3 python3-pip nginx mysql curl unzip
    fi
else
    log "[1/8] 跳过系统依赖安装（SKIP_APT=1）"
fi

command -v nginx >/dev/null || die "未安装 nginx"
python3 -c 'import venv' 2>/dev/null || die "缺少 python3-venv，请先安装"

# ---------- 2. 时区 ----------
log "[2/8] 设置时区 $TIMEZONE（影响日期统计口径）"
timedatectl set-timezone "$TIMEZONE" 2>/dev/null || echo "时区设置跳过（容器环境可能不支持）"

# ---------- 3. 数据库 ----------
log "[3/8] 准备数据库 $DB_NAME"
if [ "$DB_HOST" = "127.0.0.1" ] || [ "$DB_HOST" = "localhost" ]; then
    command -v mysql >/dev/null || die "未安装 mysql 客户端"
    if ! mysql -e "SELECT 1" >/dev/null 2>&1; then
        if [ "$PKG_MGR" = "apt" ]; then
            apt-get install -y -qq mysql-server
        else
            dnf install -y -q mysql-server && systemctl enable --now mysqld
        fi
        systemctl enable --now mysql 2>/dev/null || systemctl enable --now mysqld 2>/dev/null || true
        sleep 3
    fi
    mysql <<SQL
CREATE DATABASE IF NOT EXISTS \`${DB_NAME}\` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS '${DB_USER}'@'127.0.0.1' IDENTIFIED BY '${DB_PASS}';
CREATE USER IF NOT EXISTS '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';
ALTER USER '${DB_USER}'@'127.0.0.1' IDENTIFIED BY '${DB_PASS}';
ALTER USER '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';
GRANT ALL PRIVILEGES ON \`${DB_NAME}\`.* TO '${DB_USER}'@'127.0.0.1';
GRANT ALL PRIVILEGES ON \`${DB_NAME}\`.* TO '${DB_USER}'@'localhost';
FLUSH PRIVILEGES;
SQL
else
    echo "使用外部数据库 ${DB_HOST}:${DB_PORT}，跳过本地建库（请确保库与账号已就绪）"
fi

# ---------- 4. 后端虚拟环境与配置 ----------
log "[4/8] 创建虚拟环境并安装后端依赖"
cd "$REPO_DIR/backend"
[ -d .venv ] || python3 -m venv .venv
./.venv/bin/pip install -q --upgrade pip
./.venv/bin/pip install -q -r requirements.txt

# Redis / python-magic 在 Linux 下均非必需（代码未实际引用），无需额外安装

if [ ! -f .env ]; then
    DB_PASS_ENC="$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1],safe=''))" "$DB_PASS")"
    cat > .env <<EOF
DATABASE_URL=mysql+pymysql://${DB_USER}:${DB_PASS_ENC}@${DB_HOST}:${DB_PORT}/${DB_NAME}?charset=utf8mb4
DEBUG=false
SERVE_FRONTEND=false
HOST=127.0.0.1
PORT=${SERVER_PORT}
EOF
    chmod 600 .env
    echo "已生成 backend/.env（SECRET_KEY 将首次启动自动生成）"
else
    echo "backend/.env 已存在，保留原配置"
fi

mkdir -p _runtime/uploads _runtime backups

# ---------- 5. 初始化 / 升级数据库 ----------
log "[5/8] 初始化或升级数据库表结构"
HAS_USERS="$(mysql -N -B -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p"$DB_PASS" \
    -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='${DB_NAME}' AND table_name='users';" 2>/dev/null || echo 0)"
if [ "${HAS_USERS:-0}" = "0" ]; then
    echo "空库：按 ORM 模型建表并创建默认账号"
    PYTHONPATH=. ./.venv/bin/python scripts/init_db.py
else
    echo "已有数据库：执行 v1.4.0 幂等迁移（保留全部业务数据）"
    mysql -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" -p"$DB_PASS" "$DB_NAME" \
        < "$REPO_DIR/database/migrations/V1_4_0__upgrade.sql" || echo "迁移脚本执行异常，请人工核查"
fi

# 可选：设置管理员初始密码
if [ -n "$ADMIN_PASS" ]; then
    log "设置管理员密码"
    PYTHONPATH=. ./.venv/bin/python - "$ADMIN_PASS" <<'PYEOF'
import sys
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.user import User

new_pass = sys.argv[1]
db = SessionLocal()
try:
    user = db.query(User).filter(User.username == "admin").first()
    if user:
        user.password_hash = get_password_hash(new_pass)
        db.commit()
        print("admin 密码已更新")
    else:
        print("未找到 admin 账号，跳过")
finally:
    db.close()
PYEOF
fi

# ---------- 6. systemd 服务 ----------
log "[6/8] 注册 systemd 服务 crm-backend"
sed -e "s#/opt/crm#${REPO_DIR}#g" -e "s#^User=.*#User=${APP_USER}#" -e "s#^Group=.*#Group=${APP_USER}#" \
    "$REPO_DIR/deploy/crm-backend.service" > /etc/systemd/system/crm-backend.service
chown -R "${APP_USER}:${APP_USER}" "$REPO_DIR/backend/_runtime"
chmod 750 "$REPO_DIR/backend/_runtime"
systemctl daemon-reload
systemctl enable crm-backend >/dev/null 2>&1
systemctl restart crm-backend

# ---------- 7. Nginx 站点配置（不覆盖主配置） ----------
log "[7/8] 配置 Nginx 站点"
NGINX_CONF="/etc/nginx/sites-available/crm.conf"
if [ ! -d /etc/nginx/sites-available ]; then
    mkdir -p /etc/nginx/conf.d
    NGINX_CONF="/etc/nginx/conf.d/crm.conf"
fi
cat > "$NGINX_CONF" <<EOF
# 法律服务 CRM 站点配置（由 deploy_server.sh 生成）
server {
    listen 80;
    server_name ${DOMAIN};
    client_max_body_size 100M;

    root ${REPO_DIR}/frontend/dist;
    index index.html;

    location / {
        try_files \$uri \$uri/ /index.html;
    }

    location /static/ {
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location /api/ {
        proxy_pass http://127.0.0.1:${SERVER_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_connect_timeout 60s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }

    location /uploads/ {
        proxy_pass http://127.0.0.1:${SERVER_PORT};
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
    }

    location = /health {
        proxy_pass http://127.0.0.1:${SERVER_PORT}/health;
        access_log off;
    }
}
EOF
# 启用站点（Debian 系需要软链；RHEL 系 conf.d 直接生效）
if [ -d /etc/nginx/sites-enabled ]; then
    ln -sf "$NGINX_CONF" /etc/nginx/sites-enabled/crm.conf
    [ -e /etc/nginx/sites-enabled/default ] && rm -f /etc/nginx/sites-enabled/default
fi
nginx -t
systemctl enable nginx >/dev/null 2>&1
systemctl reload nginx || systemctl restart nginx

# ---------- 8. 防火墙与健康检查 ----------
log "[8/8] 防火墙与健康检查"
if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw allow 80/tcp >/dev/null 2>&1 || true
    ufw allow 443/tcp >/dev/null 2>&1 || true
elif command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    firewall-cmd --permanent --add-service=http >/dev/null 2>&1 || true
    firewall-cmd --permanent --add-service=https >/dev/null 2>&1 || true
    firewall-cmd --reload >/dev/null 2>&1 || true
fi

sleep 3
if curl -fsS "http://127.0.0.1:${SERVER_PORT}/health" >/dev/null 2>&1; then
    echo "后端健康检查通过"
else
    echo "后端未就绪，请查看日志：journalctl -u crm-backend -n 120 --no-pager"
    exit 1
fi

# 可选 HTTPS
if [ "$ENABLE_HTTPS" = "1" ] && [ "$DOMAIN" != "_" ]; then
    log "申请 Let's Encrypt 证书"
    if [ "$PKG_MGR" = "apt" ]; then
        apt-get install -y -qq certbot python3-certbot-nginx
    else
        dnf install -y -q certbot python3-certbot-nginx
    fi
    certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "admin@${DOMAIN}" --redirect || \
        echo "证书申请失败（请确认域名已解析到本机 80 端口）"
fi

# ---------- 完成 ----------
ACCESS_HOST="${DOMAIN}"
[ "$ACCESS_HOST" = "_" ] && ACCESS_HOST="$(hostname -I | awk '{print $1}')"
cat <<EOF

=============================================================
 部署完成
-------------------------------------------------------------
 访问地址 : http://${ACCESS_HOST}/
 默认账号 : admin / ${ADMIN_PASS:-admin123}
 数据库   : ${DB_USER}@${DB_HOST}:${DB_PORT}/${DB_NAME}
 安装目录 : ${REPO_DIR}
 后端端口 : 127.0.0.1:${SERVER_PORT}（仅本机，由 Nginx 反代）
-------------------------------------------------------------
 常用命令：
   systemctl status crm-backend      查看状态
   journalctl -u crm-backend -f      实时日志
   systemctl restart crm-backend     重启
   每日备份：echo "30 2 * * * cd ${REPO_DIR}/backend && ./.venv/bin/python scripts/daily_backup.py --keep-days 30" | crontab -
-------------------------------------------------------------
 安全提醒：
   1) 请立即登录修改默认密码
   2) 阿里云安全组只需放行 22 / 80 / 443，切勿放行 ${SERVER_PORT}
=============================================================
EOF
