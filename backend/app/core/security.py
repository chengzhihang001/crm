"""
安全工具模块：密码哈希、JWT 签发/校验、令牌吊销黑名单
"""
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import uuid4

from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

# 密码加密上下文
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# OAuth2 scheme
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

# 已吊销令牌黑名单：jti -> 过期时间戳（秒）。单进程内存实现，进程重启后清空。
_revoked_tokens: dict[str, float] = {}
_revoked_lock = threading.Lock()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码"""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """获取密码哈希"""
    return pwd_context.hash(password)


def _encode_token(data: dict, expires_delta: timedelta, token_type: str) -> str:
    """签发带类型与唯一标识（jti）的 JWT。

    Args:
        data: 载荷数据（至少包含 sub）。
        expires_delta: 有效期。
        token_type: 令牌类型，access 或 refresh。

    Returns:
        str: 编码后的 JWT 字符串。
    """
    now = datetime.now(timezone.utc)
    to_encode = dict(data)
    to_encode.update({
        "exp": now + expires_delta,
        "iat": now,
        "type": token_type,
        "jti": uuid4().hex,
    })
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """创建访问令牌"""
    delta = expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return _encode_token(data, delta, "access")


def create_refresh_token(data: dict) -> str:
    """创建刷新令牌"""
    return _encode_token(data, timedelta(minutes=settings.REFRESH_TOKEN_EXPIRE_MINUTES), "refresh")


def _decode_raw(token: str) -> Optional[dict]:
    """仅做签名与过期校验，不检查令牌类型和黑名单。

    Args:
        token: JWT 字符串。

    Returns:
        Optional[dict]: 载荷字典；无效或过期返回 None。
    """
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None


def is_token_revoked(payload: dict) -> bool:
    """判断令牌是否已被吊销。

    Args:
        payload: 已解码的 JWT 载荷。

    Returns:
        bool: 已吊销返回 True。
    """
    jti = payload.get("jti")
    if not jti:
        return False
    now_ts = time.time()
    with _revoked_lock:
        exp = _revoked_tokens.get(jti)
        if exp is None:
            return False
        if exp <= now_ts:
            _revoked_tokens.pop(jti, None)
            return False
        return True


def revoke_token(token: str, expected_type: Optional[str] = None) -> bool:
    """将令牌加入吊销黑名单（登出、刷新令牌轮换时使用）。

    Args:
        token: 待吊销的 JWT。
        expected_type: 期望的令牌类型；不匹配时不吊销。

    Returns:
        bool: 吊销成功返回 True。
    """
    payload = _decode_raw(token)
    if not payload:
        return False
    if expected_type and payload.get("type") != expected_type:
        return False
    jti = payload.get("jti")
    if not jti:
        return False
    exp = float(payload.get("exp") or (time.time() + settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60))
    now_ts = time.time()
    with _revoked_lock:
        # 顺带清理已过期的黑名单记录，避免内存持续增长
        for key in [k for k, v in _revoked_tokens.items() if v <= now_ts]:
            _revoked_tokens.pop(key, None)
        _revoked_tokens[jti] = exp
    return True


def decode_token(token: str, expected_type: str = "access") -> Optional[dict]:
    """解码令牌并校验类型与吊销状态。

    Args:
        token: JWT 字符串。
        expected_type: 期望的令牌类型，默认只接受 access 令牌（refresh 令牌不能当访问令牌使用）。

    Returns:
        Optional[dict]: 校验通过返回载荷，否则返回 None。
    """
    payload = _decode_raw(token)
    if not payload:
        return None
    if expected_type and payload.get("type") != expected_type:
        return None
    if is_token_revoked(payload):
        return None
    return payload
