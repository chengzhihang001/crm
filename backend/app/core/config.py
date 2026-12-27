"""
核心配置模块
"""
import logging
import secrets
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)

# 禁止使用的弱密钥/示例密钥（出现在环境变量或 .env 中时启动直接报错）
_WEAK_SECRET_KEYS = {
    "",
    "your-secret-key-here-change-in-production",
    "change-this-to-a-random-secret-key-in-production",
    "secret",
    "changeme",
}

# 自动生成的 JWT 密钥落盘位置：backend/_runtime/.jwt_secret（_runtime 已被 .gitignore 忽略）
_SECRET_KEY_FILE = Path(__file__).resolve().parents[2] / "_runtime" / ".jwt_secret"


def _load_or_create_secret_key() -> str:
    """读取持久化的 JWT 密钥，不存在时生成高强度随机密钥并落盘。

    Returns:
        str: 至少 32 位的 JWT 签名密钥。
    """
    if _SECRET_KEY_FILE.exists():
        existing = _SECRET_KEY_FILE.read_text(encoding="utf-8").strip()
        if len(existing) >= 32:
            return existing
    key = secrets.token_urlsafe(48)
    _SECRET_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    _SECRET_KEY_FILE.write_text(key, encoding="utf-8")
    logger.warning("未配置环境变量 SECRET_KEY，已自动生成随机密钥并保存到 %s", _SECRET_KEY_FILE)
    return key


class Settings(BaseSettings):
    """应用配置"""

    # 项目信息
    PROJECT_NAME: str = "法律服务 CRM 系统"
    VERSION: str = "1.4.1"

    # 服务器配置
    HOST: str = "0.0.0.0"
    PORT: int = 8008
    # 默认关闭调试模式（生产安全）；本地开发可在 backend/.env 中设置 DEBUG=true
    DEBUG: bool = False

    # API配置
    API_V1_STR: str = "/api/v1"

    # 数据库配置（使用 MySQL；不内置默认密码，须在 .env 或环境变量 DATABASE_URL 中显式配置）
    DATABASE_URL: str = ""

    # Redis配置
    REDIS_URL: str = "redis://localhost:6379/0"

    # JWT配置：未显式配置时自动生成随机密钥并持久化到 _runtime/.jwt_secret
    SECRET_KEY: str = Field(default_factory=_load_or_create_secret_key)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 10080  # 7天

    # CORS配置
    CORS_ORIGINS: List[str] = [
        "http://localhost:3030",
        "http://127.0.0.1:3030",
    ]

    # 文件上传配置
    UPLOAD_DIR: str = "uploads"
    MAX_FILE_SIZE: int = 100 * 1024 * 1024  # 100MB

    # 生产一体化：后端托管前端构建产物（开启后访问根路径即可打开系统，无需 Node）
    SERVE_FRONTEND: bool = False
    FRONTEND_DIST_DIR: str = ""

    # MySQL 客户端工具目录（mysqldump/mysql；为空时自动查找 PATH、项目内置 _runtime 及常见安装目录）
    MYSQL_BIN_DIR: str = ""

    # 日志配置
    LOG_LEVEL: str = "INFO"

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        """校验数据库连接串非空且格式合法，避免硬编码默认口令连接。"""
        val = (v or "").strip()
        if not val or "://" not in val:
            raise ValueError("未配置有效的 DATABASE_URL，请在 backend/.env 或环境变量中设置数据库连接串（参考 .env.production.example）")
        return val

    @field_validator("SECRET_KEY")
    @classmethod
    def _validate_secret_key(cls, value: str) -> str:
        """校验 JWT 密钥强度，拒绝示例/占位密钥。

        Args:
            value: 配置的 SECRET_KEY。

        Returns:
            str: 去除首尾空白后的密钥。

        Raises:
            ValueError: 密钥为空、为已知弱密钥或长度不足 32 位。
        """
        key = (value or "").strip()
        if key.lower() in _WEAK_SECRET_KEYS or len(key) < 32:
            raise ValueError(
                "SECRET_KEY 未配置或强度不足：请在环境变量或 backend/.env 中设置至少 32 位的随机字符串"
            )
        return key

    class Config:
        env_file = ".env"


settings = Settings()
