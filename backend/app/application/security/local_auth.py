"""
本地账号管理、密码哈希、登录限流与 JWT 令牌编解码。

账号数据与自动生成的持久化签名密钥存储在 ``SystemConfigKey.AuthAccounts`` 中，
兼容 SQLite 与 PostgreSQL，并随完整备份一同持久化。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from collections import deque
from typing import Any, Optional

import jwt

from app.application.configuration import get_configured_system_config
from app.application.security.admin import FULL_PERMISSIONS, UserSnapshot
from app.runtime.settings import get_runtime_setting
from app.schemas.token import TokenPayload
from app.schemas.types import SystemConfigKey

try:
    import bcrypt as _bcrypt
except ImportError:  # pragma: no cover - 缺少原生 bcrypt 时退回标准库 PBKDF2
    _bcrypt = None

JWT_ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 6
MAX_PASSWORD_LENGTH = 128
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.\-@]{1,64}$")
_PBKDF2_ITERATIONS = 310_000

# 失败登录滑动窗口限流：同一来源 5 分钟内最多允许 10 次失败
_LOGIN_WINDOW_SECONDS = 300.0
_LOGIN_MAX_FAILURES = 10
_RESOURCE_TOKEN_MIN_SECONDS = 60 * 60 * 12

_store_lock = threading.RLock()
_rate_lock = threading.Lock()
_failed_attempts: dict[str, deque[float]] = {}


class AuthError(ValueError):
    """
    面向调用方的认证或账号校验错误，不含敏感凭据。
    """


class AuthRateLimitError(AuthError):
    """
    短时间内登录失败次数过多时抛出。
    """


def _config_store() -> Any:
    """
    获取当前系统配置存储入口，启动早期回退到 ``SystemConfigOper`` 单例。

    :return: 具备 ``get`` 与 ``set`` 方法的配置存储对象
    """
    try:
        return get_configured_system_config()
    except Exception:
        from app.db.oper.systemconfig import SystemConfigOper

        return SystemConfigOper()


def _load_state() -> dict[str, Any]:
    """
    读取本地认证状态字典，保证结构完整。

    :return: 含 ``accounts`` 与可选签名密钥的浅拷贝字典
    """
    raw = _config_store().get(SystemConfigKey.AuthAccounts)
    if not isinstance(raw, dict):
        return {"accounts": []}
    accounts = raw.get("accounts")
    return {
        **raw,
        "accounts": list(accounts) if isinstance(accounts, list) else [],
    }


def _save_state(state: dict[str, Any]) -> None:
    """
    将本地认证状态原子写回 ``SystemConfigKey.AuthAccounts``。

    :param state: 待持久化的完整认证状态
    """
    _config_store().set(SystemConfigKey.AuthAccounts, state)


def _hash_password(password: str) -> str:
    """
    使用 bcrypt 生成加盐密码哈希；若环境缺少 bcrypt 则使用 PBKDF2-HMAC-SHA256。

    :param password: 明文密码
    :return: 可持久化存储的密码哈希字符串
    """
    encoded = password.encode("utf-8")
    if _bcrypt is not None:
        # bcrypt 规范截断 72 字节；提前做 SHA-256 预摘要避免长密码截断碰撞。
        digest = base64.b64encode(hashlib.sha256(encoded).digest())
        hashed = _bcrypt.hashpw(digest, _bcrypt.gensalt(rounds=12)).decode("ascii")
        return f"bcrypt-sha256${hashed}"
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", encoded, salt, _PBKDF2_ITERATIONS)
    return (
        f"pbkdf2-sha256${_PBKDF2_ITERATIONS}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(derived).decode('ascii')}"
    )


def _verify_password(password: str, stored_hash: str) -> bool:
    """
    恒定时间校验明文密码与已存储哈希是否匹配。

    :param password: 待校验明文密码
    :param stored_hash: 数据库中保存的哈希字符串
    :return: 密码匹配时返回 True
    """
    if not password or not stored_hash:
        return False
    encoded = password.encode("utf-8")
    try:
        if stored_hash.startswith("bcrypt-sha256$") and _bcrypt is not None:
            raw_hash = stored_hash.split("$", 1)[1].encode("ascii")
            digest = base64.b64encode(hashlib.sha256(encoded).digest())
            return bool(_bcrypt.checkpw(digest, raw_hash))
        if stored_hash.startswith(("$2a$", "$2b$", "$2y$")) and _bcrypt is not None:
            return bool(_bcrypt.checkpw(encoded[:72], stored_hash.encode("ascii")))
        if stored_hash.startswith("pbkdf2-sha256$"):
            _, iter_str, salt_b64, hash_b64 = stored_hash.split("$", 3)
            iterations = int(iter_str)
            salt = base64.b64decode(salt_b64.encode("ascii"))
            expected = base64.b64decode(hash_b64.encode("ascii"))
            derived = hashlib.pbkdf2_hmac("sha256", encoded, salt, iterations)
            return hmac.compare_digest(derived, expected)
    except Exception:
        return False
    return False


def _validate_username(username: str) -> str:
    """
    校验并规范化登录用户名。

    :param username: 原始用户名
    :return: 去除首尾空白后的合法用户名
    :raises AuthError: 用户名格式不合法
    """
    cleaned = str(username or "").strip()
    if not _USERNAME_PATTERN.fullmatch(cleaned):
        raise AuthError("用户名仅支持 1~64 位字母、数字、下划线、点、横线或 @")
    return cleaned


def _validate_password(password: str) -> str:
    """
    校验新密码长度要求。

    :param password: 待校验密码
    :return: 原样返回合法密码
    :raises AuthError: 密码过短或过长
    """
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"密码长度不能少于 {MIN_PASSWORD_LENGTH} 位")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise AuthError(f"密码长度不能超过 {MAX_PASSWORD_LENGTH} 位")
    return password


def _ensure_signing_secret(key_field: str, env_name: str) -> str:
    """
    获取稳定签名密钥：若部署环境变量已显式指定则优先使用，否则持久化随机密钥。

    :param key_field: 存储在 ``AuthAccounts`` 中的字段名
    :param env_name: 对应的环境变量与运行时设置名
    :return: 非空签名密钥字符串
    """
    explicit = os.environ.get(env_name, "").strip()
    if explicit:
        return explicit
    with _store_lock:
        state = _load_state()
        existing = str(state.get(key_field) or "").strip()
        if existing:
            return existing
        runtime_val = str(get_runtime_setting(env_name, "") or "").strip()
        secret = runtime_val if len(runtime_val) >= 24 else secrets.token_urlsafe(32)
        state[key_field] = secret
        _save_state(state)
        return secret


def _access_secret() -> str:
    """
    返回用于签发和校验访问令牌的稳定密钥。
    """
    return _ensure_signing_secret("jwt_secret", "SECRET_KEY")


def _resource_secret() -> str:
    """
    返回用于签发和校验资源 Cookie 令牌的稳定密钥。
    """
    return _ensure_signing_secret("resource_secret", "RESOURCE_SECRET_KEY")


def _record_to_snapshot(record: dict[str, Any]) -> UserSnapshot:
    """
    将账号记录转换为不可变用户快照。

    :param record: 存储的账号字典
    :return: ``UserSnapshot`` 实例
    """
    is_super = bool(record.get("is_superuser", True))
    perms = dict(FULL_PERMISSIONS) if is_super else dict(record.get("permissions") or {})
    return UserSnapshot(
        id=int(record["id"]),
        name=str(record["name"]),
        email=record.get("email"),
        is_active=bool(record.get("is_active", True)),
        is_superuser=is_super,
        avatar=record.get("avatar"),
        is_otp=False,
        permissions=perms,
        settings=dict(record.get("settings") or {}),
        notification_identity="",
        account_type="local",
        authorization_id=None,
    )


def get_initial_username() -> str:
    """
    返回首次初始化页面推荐的默认管理员用户名。

    :return: 环境配置的 ``SUPERUSER`` 或默认值 ``admin``
    """
    configured = str(get_runtime_setting("SUPERUSER", "") or "").strip()
    if configured and _USERNAME_PATTERN.fullmatch(configured):
        return configured
    return "admin"


def is_initialized() -> bool:
    """
    判断系统是否已完成管理员账号初始化。

    :return: 至少存在一个已配置密码哈希的账号时返回 True
    """
    with _store_lock:
        state = _load_state()
        return any(
            isinstance(item, dict) and item.get("name") and item.get("password_hash")
            for item in state.get("accounts", [])
        )


def setup_admin(username: str, password: str) -> UserSnapshot:
    """
    首次启动时创建超级管理员账号；已初始化时拒绝重复执行。

    :param username: 管理员用户名
    :param password: 初始密码
    :return: 新建管理员的用户快照
    :raises AuthError: 已初始化或输入不合法
    """
    clean_name = _validate_username(username)
    clean_password = _validate_password(password)
    with _store_lock:
        state = _load_state()
        if any(
            isinstance(item, dict) and item.get("name") and item.get("password_hash")
            for item in state.get("accounts", [])
        ):
            raise AuthError("系统已完成初始化，请直接登录")
        now = time.time()
        record = {
            "id": 1,
            "name": clean_name,
            "password_hash": _hash_password(clean_password),
            "is_active": True,
            "is_superuser": True,
            "token_version": 1,
            "created_at": now,
            "updated_at": now,
        }
        state["accounts"] = [record]
        if not state.get("jwt_secret"):
            state["jwt_secret"] = secrets.token_urlsafe(32)
        if not state.get("resource_secret"):
            state["resource_secret"] = secrets.token_urlsafe(32)
        _save_state(state)
        return _record_to_snapshot(record)


def _prune_attempts(bucket: deque[float], now: float) -> None:
    """
    清理滑动窗口之外的失败记录。
    """
    cutoff = now - _LOGIN_WINDOW_SECONDS
    while bucket and bucket[0] < cutoff:
        bucket.popleft()


def check_login_rate_limit(client_key: str) -> None:
    """
    校验来源是否处于登录失败冷却窗口。

    :param client_key: 客户端 IP 或标识键
    :raises AuthRateLimitError: 超出窗口内允许的最大失败次数
    """
    now = time.monotonic()
    with _rate_lock:
        bucket = _failed_attempts.get(client_key)
        if not bucket:
            return
        _prune_attempts(bucket, now)
        if len(bucket) >= _LOGIN_MAX_FAILURES:
            retry_after = max(1, int(_LOGIN_WINDOW_SECONDS - (now - bucket[0])))
            raise AuthRateLimitError(f"登录失败次数过多，请在 {retry_after} 秒后再试")


def record_login_failure(client_key: str) -> None:
    """
    记录一次登录失败用于防暴力破解限流。

    :param client_key: 客户端 IP 或标识键
    """
    now = time.monotonic()
    with _rate_lock:
        bucket = _failed_attempts.setdefault(client_key, deque())
        _prune_attempts(bucket, now)
        bucket.append(now)


def clear_login_failures(client_key: str) -> None:
    """
    登录成功后清空该来源的失败计数。

    :param client_key: 客户端 IP 或标识键
    """
    with _rate_lock:
        _failed_attempts.pop(client_key, None)


def authenticate(username: str, password: str, *, client_key: str = "") -> Optional[UserSnapshot]:
    """
    校验本地用户名和密码，并执行失败次数限流。

    :param username: 登录用户名
    :param password: 登录密码
    :param client_key: 客户端来源标识，用于防爆破限流
    :return: 验证通过的用户快照；失败时返回 None
    :raises AuthRateLimitError: 来源触发限流
    """
    if client_key:
        check_login_rate_limit(client_key)
    cleaned_name = str(username or "").strip()
    if not cleaned_name or not password:
        if client_key:
            record_login_failure(client_key)
        return None
    with _store_lock:
        state = _load_state()
        match = next(
            (
                item
                for item in state.get("accounts", [])
                if isinstance(item, dict) and str(item.get("name") or "") == cleaned_name
            ),
            None,
        )
    if not match or not match.get("is_active", True):
        if client_key:
            record_login_failure(client_key)
        return None
    if not _verify_password(password, str(match.get("password_hash") or "")):
        if client_key:
            record_login_failure(client_key)
        return None
    if client_key:
        clear_login_failures(client_key)
    return _record_to_snapshot(match)


def get_account_record(user_id: int) -> Optional[dict[str, Any]]:
    """
    按用户 ID 读取账号存储记录。

    :param user_id: 用户整数 ID
    :return: 账号字典副本；不存在时返回 None
    """
    with _store_lock:
        state = _load_state()
        for item in state.get("accounts", []):
            if isinstance(item, dict) and int(item.get("id", 0)) == int(user_id):
                return dict(item)
    return None


def get_user_by_id(user_id: int) -> Optional[UserSnapshot]:
    """
    按用户 ID 返回只读用户快照。

    :param user_id: 用户整数 ID
    :return: 用户快照；不存在时返回 None
    """
    record = get_account_record(user_id)
    return _record_to_snapshot(record) if record is not None else None


def get_primary_admin() -> Optional[UserSnapshot]:
    """
    返回主超级管理员快照（供 API Key/Token 鉴权绑定主体）。

    :return: 首个启用的超级管理员快照；未初始化时返回 None
    """
    with _store_lock:
        state = _load_state()
        for item in state.get("accounts", []):
            if isinstance(item, dict) and item.get("is_active", True) and item.get("is_superuser", False):
                return _record_to_snapshot(item)
    return None


def change_password(user_id: int, current_password: str, new_password: str) -> UserSnapshot:
    """
    校验原密码后更新密码哈希并递增令牌版本号，立即吊销旧会话令牌。

    :param user_id: 当前登录用户 ID
    :param current_password: 原密码
    :param new_password: 新密码
    :return: 更新后的用户快照
    :raises AuthError: 原密码错误、新密码不合法或账号不存在
    """
    clean_new = _validate_password(new_password)
    with _store_lock:
        state = _load_state()
        accounts = state.get("accounts", [])
        target = next(
            (item for item in accounts if isinstance(item, dict) and int(item.get("id", 0)) == int(user_id)),
            None,
        )
        if target is None:
            raise AuthError("用户不存在")
        if not _verify_password(current_password, str(target.get("password_hash") or "")):
            raise AuthError("当前密码不正确")
        if current_password == clean_new:
            raise AuthError("新密码不能与当前密码相同")
        target["password_hash"] = _hash_password(clean_new)
        target["token_version"] = int(target.get("token_version", 1)) + 1
        target["updated_at"] = time.time()
        _save_state(state)
        return _record_to_snapshot(target)


def bump_token_version(user_id: int) -> None:
    """
    递增指定用户的令牌版本号以注销其所有已签发会话。

    :param user_id: 用户 ID
    """
    with _store_lock:
        state = _load_state()
        for item in state.get("accounts", []):
            if isinstance(item, dict) and int(item.get("id", 0)) == int(user_id):
                item["token_version"] = int(item.get("token_version", 1)) + 1
                item["updated_at"] = time.time()
                _save_state(state)
                return


def _token_version_for(user_id: int) -> int:
    """
    读取账号当前有效令牌版本号。
    """
    record = get_account_record(user_id)
    return int(record.get("token_version", 1)) if record else 1


def create_access_token(user: UserSnapshot, *, remember: bool = True) -> str:
    """
    为用户签发 HS256 访问令牌（JWT）。

    :param user: 已通过认证的用户快照
    :param remember: 为 True 时使用系统配置的有效期（默认 8 天），否则为 24 小时
    :return: 编码后的 JWT 字符串
    """
    configured_minutes = int(get_runtime_setting("ACCESS_TOKEN_EXPIRE_MINUTES", 60 * 24 * 8) or (60 * 24 * 8))
    ttl_seconds = max(300, configured_minutes * 60) if remember else 60 * 60 * 24
    now = int(time.time())
    payload = {
        "sub": str(user.id),
        "username": user.name,
        "super_user": bool(user.is_superuser),
        "level": 2,
        "tv": _token_version_for(user.id),
        "purpose": "authentication",
        "iat": now,
        "exp": now + ttl_seconds,
    }
    return jwt.encode(payload, _access_secret(), algorithm=JWT_ALGORITHM)


def create_resource_token(user: UserSnapshot | TokenPayload) -> str:
    """
    签发用于浏览器图片、阅读页和流式资源的 HttpOnly Cookie 令牌。

    :param user: 用户快照或已校验的访问载荷
    :return: 编码后的资源 JWT 字符串
    """
    uid = int(user.id if isinstance(user, UserSnapshot) else (user.sub or 0))
    username = user.name if isinstance(user, UserSnapshot) else (user.username or "")
    super_user = bool(user.is_superuser if isinstance(user, UserSnapshot) else user.super_user)
    configured = int(get_runtime_setting("RESOURCE_ACCESS_TOKEN_EXPIRE_SECONDS", 60 * 30) or 1800)
    # 至少保留 12 小时有效期，避免长篇阅读期间封面和页面图片中途失效。
    ttl_seconds = max(_RESOURCE_TOKEN_MIN_SECONDS, configured)
    now = int(time.time())
    payload = {
        "sub": str(uid),
        "username": username,
        "super_user": super_user,
        "level": 2,
        "tv": _token_version_for(uid),
        "purpose": "resource",
        "iat": now,
        "exp": now + ttl_seconds,
    }
    return jwt.encode(payload, _resource_secret(), algorithm=JWT_ALGORITHM)


def _decode_jwt(token: str, *, secret: str, expected_purpose: str) -> Optional[TokenPayload]:
    """
    校验 JWT 签名、过期时间、用途与账号令牌版本。

    :param token: 待验证的 JWT 字符串
    :param secret: 对应签名密钥
    :param expected_purpose: 期望的令牌用途（``authentication`` 或 ``resource``）
    :return: 通过校验的 ``TokenPayload``；任一校验失败返回 None
    """
    if not token or not isinstance(token, str):
        return None
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "purpose"]},
        )
    except jwt.PyJWTError:
        return None
    if claims.get("purpose") != expected_purpose:
        return None
    try:
        uid = int(claims["sub"])
    except (KeyError, TypeError, ValueError):
        return None
    record = get_account_record(uid)
    if not record or not record.get("is_active", True):
        return None
    if int(claims.get("tv", 0)) != int(record.get("token_version", 1)):
        return None
    return TokenPayload(
        sub=uid,
        username=str(record["name"]),
        super_user=bool(record.get("is_superuser", False)),
        level=2,
        purpose=expected_purpose,
    )


def decode_access_token(token: str) -> Optional[TokenPayload]:
    """
    校验并解析访问 JWT。

    :param token: Bearer 访问令牌
    :return: 有效主体载荷或 None
    """
    return _decode_jwt(token, secret=_access_secret(), expected_purpose="authentication")


def decode_resource_token(token: str) -> Optional[TokenPayload]:
    """
    校验并解析资源 Cookie JWT。

    :param token: 资源令牌
    :return: 有效主体载荷或 None
    """
    return _decode_jwt(token, secret=_resource_secret(), expected_purpose="resource")


def verify_api_token(raw_token: Optional[str]) -> bool:
    """
    恒定时间比对系统配置的全局 ``API_TOKEN``。

    :param raw_token: 调用方提交的令牌
    :return: 与已配置非空 ``API_TOKEN`` 一致时返回 True
    """
    candidate = str(raw_token or "").strip()
    if not candidate:
        return False
    expected = str(get_runtime_setting("API_TOKEN", "") or "").strip()
    if not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def api_token_payload() -> TokenPayload:
    """
    构造通过全局 ``API_TOKEN`` 认证后的管理员主体载荷。

    :return: 对应主管理员的 ``TokenPayload``
    """
    admin = get_primary_admin()
    if admin is not None:
        return TokenPayload(
            sub=admin.id,
            username=admin.name,
            super_user=True,
            level=2,
            purpose="api_token",
        )
    return TokenPayload(
        sub=1,
        username=get_initial_username(),
        super_user=True,
        level=2,
        purpose="api_token",
    )


def resource_cookie_max_age() -> int:
    """
    返回资源 Cookie 的 ``Max-Age`` 秒数。

    :return: 不低于 12 小时的秒数
    """
    configured = int(get_runtime_setting("RESOURCE_ACCESS_TOKEN_EXPIRE_SECONDS", 60 * 30) or 1800)
    return max(_RESOURCE_TOKEN_MIN_SECONDS, configured)
