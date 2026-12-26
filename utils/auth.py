import asyncio
import uuid
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any

import anyio
import jwt
from fastapi import Header, Depends, HTTPException
from redis.exceptions import ResponseError
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_conf import get_db
from config.jwt_config import (
    JWT_SECRET_KEY,
    JWT_ALGORITHM,
    ACCESS_TOKEN_EXPIRE,
    REFRESH_TOKEN_EXPIRE
)

logger = logging.getLogger(__name__)


# ── JWT 编解码（PyJWT 为纯同步实现，统一丢到线程池，避免阻塞事件循环） ──

def _jwt_encode_sync(payload: dict) -> str:
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def _jwt_decode_sync(token: str) -> Dict[str, Any]:
    return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])


async def encode_jwt(payload: dict) -> str:
    return await anyio.to_thread.run_sync(_jwt_encode_sync, payload)


async def decode_jwt(token: str) -> Dict[str, Any]:
    return await anyio.to_thread.run_sync(_jwt_decode_sync, token)


# ── Token 生成（每个 token 带唯一 jti） ──────────────────────────────

async def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    to_encode["type"] = "access"
    to_encode["jti"] = str(uuid.uuid4())
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + ACCESS_TOKEN_EXPIRE
    to_encode["exp"] = int(expire.timestamp())
    return await encode_jwt(to_encode)


async def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    to_encode["type"] = "refresh"
    to_encode["jti"] = str(uuid.uuid4())
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + REFRESH_TOKEN_EXPIRE
    to_encode["exp"] = int(expire.timestamp())
    return await encode_jwt(to_encode)


async def create_tokens(user_id: int, token_version: int = 0) -> Dict[str, Any]:
    token_data = {"sub": str(user_id), "tv": token_version}
    access_token = await create_access_token(token_data)
    refresh_token = await create_refresh_token(token_data)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": int(ACCESS_TOKEN_EXPIRE.total_seconds())
    }


# ── Redis 黑名单 / 会话管理 ──────────────────────────────────────────
#
# Redis 故障策略（统一约定，见 AGENTS.md「鉴权」）：
#   - 认证凭证（黑名单 / active jti）：fail-closed —— 抛 503 拒绝请求。
#     凭证校验是安全边界，Redis 不可用时放行等于撤销/轮换机制全部失效。
#   - 限流（utils/rate_limit.py）与缓存（config/cache_config.py）：fail-open 放行。
#
# Key 设计（黑名单用 SET 类型，O(1) 查询且避免读-改-写的并发覆盖）：
#   token:blacklist:{user_id}            -> SET，已撤销的 jti 集合
#   token:active_access:{user_id}        -> 当前有效 access jti（单个字符串）
#   token:active_refresh:{user_id}       -> 当前有效 refresh jti（单个字符串）
#
# 刷新时：旧 refresh jti + 旧 access jti 全部 SADD 进黑名单，再写入新的 active 值。
# 黑名单统一按 REFRESH_TOKEN_EXPIRE 窗口过期（超过窗口的 token 本身也已过期）。
#
# 兼容说明：黑名单曾是「逗号分隔字符串」。旧格式残留的 key 会让 SADD 报
# WRONGTYPE，此时删除该 key 重建（旧 jti 至少已闲置一个刷新窗口，风险可忽略）。

TOKEN_BLACKLIST_PREFIX = "token:blacklist"
TOKEN_ACTIVE_ACCESS_PREFIX = "token:active_access"
TOKEN_ACTIVE_REFRESH_PREFIX = "token:active_refresh"

_BLACKLIST_TTL = int(REFRESH_TOKEN_EXPIRE.total_seconds())


async def _add_to_blacklist(user_id: int, *jti_list: Optional[str]) -> None:
    """把若干 jti 加入黑名单 SET。Redis 故障时抛 503（fail-closed）。"""
    from config.cache_config import redis_client
    jti_list = [j for j in jti_list if j]
    if not jti_list:
        return
    key = f"{TOKEN_BLACKLIST_PREFIX}:{user_id}"
    try:
        try:
            await redis_client.sadd(key, *jti_list)
        except ResponseError as e:
            if "WRONGTYPE" not in str(e):
                raise
            # 旧格式（逗号分隔字符串）残留：删除重建
            await redis_client.delete(key)
            await redis_client.sadd(key, *jti_list)
        await redis_client.expire(key, _BLACKLIST_TTL)
    except Exception:
        logger.exception("黑名单写入失败 user_id=%s", user_id)
        raise HTTPException(status_code=503, detail="认证服务暂时不可用，请稍后重试")


async def _in_blacklist(user_id: int, jti: Optional[str]) -> bool:
    if not jti:
        return False
    from config.cache_config import redis_client
    key = f"{TOKEN_BLACKLIST_PREFIX}:{user_id}"
    try:
        try:
            return bool(await redis_client.sismember(key, jti))
        except ResponseError as e:
            if "WRONGTYPE" not in str(e):
                raise
            # 旧格式残留：当黑名单为空处理，等待写入方重建
            return False
    except Exception:
        logger.exception("黑名单查询失败 user_id=%s", user_id)
        raise HTTPException(status_code=503, detail="认证服务暂时不可用，请稍后重试")


async def _set_active(user_id: int, token_type: str, jti: str) -> None:
    from config.cache_config import redis_client
    key = f"{TOKEN_ACTIVE_ACCESS_PREFIX if token_type == 'access' else TOKEN_ACTIVE_REFRESH_PREFIX}:{user_id}"
    try:
        await redis_client.setex(key, int(REFRESH_TOKEN_EXPIRE.total_seconds()), jti)
    except Exception:
        logger.exception("active token 写入失败 user_id=%s type=%s", user_id, token_type)
        raise HTTPException(status_code=503, detail="认证服务暂时不可用，请稍后重试")


async def _get_active(user_id: int, token_type: str) -> Optional[str]:
    from config.cache_config import redis_client
    key = f"{TOKEN_ACTIVE_ACCESS_PREFIX if token_type == 'access' else TOKEN_ACTIVE_REFRESH_PREFIX}:{user_id}"
    try:
        return await redis_client.get(key)
    except Exception:
        logger.exception("active token 读取失败 user_id=%s type=%s", user_id, token_type)
        raise HTTPException(status_code=503, detail="认证服务暂时不可用，请稍后重试")


# ── 登录 / 刷新 ──────────────────────────────────────────────────────

async def create_login_tokens(user_id: int, token_version: int = 0) -> Dict[str, Any]:
    """登录：生成新 token 并登记 active jti（覆盖旧会话）"""
    tokens = await create_tokens(user_id, token_version)
    access_jti = (await decode_jwt(tokens["access_token"]))["jti"]
    refresh_jti = (await decode_jwt(tokens["refresh_token"]))["jti"]
    await _set_active(user_id, "access", access_jti)
    await _set_active(user_id, "refresh", refresh_jti)
    return tokens


# 按 user_id 串行化 refresh，消除多标签页并发刷新时的竞态（复用检测 + 原子轮换）
_ROTATE_LOCKS: dict[int, asyncio.Lock] = {}


def _rotate_lock(user_id: int) -> asyncio.Lock:
    return _ROTATE_LOCKS.setdefault(user_id, asyncio.Lock())


async def rotate_tokens(user_id: int, old_refresh_token: str, db: AsyncSession) -> Dict[str, Any]:
    """刷新：作废旧 access + 旧 refresh，签发新的一对并自增 token_version（单会话策略）。

    在按 user_id 的锁内校验「当前 active refresh == 提交 jti」，重复使用一个已轮换的
    refresh 会撤销该用户全部 token（复用检测），避免并发刷新互相顶掉或旧 token 复活。
    """
    from crud.user import bump_token_version

    async with _rotate_lock(user_id):
        old_payload = await decode_jwt(old_refresh_token)
        old_refresh_jti = old_payload.get("jti")
        active_refresh = await _get_active(user_id, "refresh")
        if active_refresh is None or old_refresh_jti != active_refresh:
            await bump_token_version(db, user_id)
            raise HTTPException(status_code=401, detail="Refresh token has been revoked or reused")

        old_access_jti = await _get_active(user_id, "access")
        await _add_to_blacklist(user_id, old_access_jti, old_refresh_jti)

        new_version = await bump_token_version(db, user_id)
        tokens = await create_tokens(user_id, new_version)
        access_jti = (await decode_jwt(tokens["access_token"]))["jti"]
        refresh_jti = (await decode_jwt(tokens["refresh_token"]))["jti"]
        await _set_active(user_id, "access", access_jti)
        await _set_active(user_id, "refresh", refresh_jti)
        return tokens


# ── 撤销（改密码 / 删除用户） ────────────────────────────────────────

async def revoke_user_tokens(user_id: int) -> None:
    """撤销该用户当前所有 access + refresh token。

    Redis 故障时不抛出：调用方（如删除用户）已完成软删除，
    此后 get_current_user 查不到用户同样会 401，token 自然失效。
    """
    from config.cache_config import redis_client
    try:
        old_access_jti = await _get_active(user_id, "access")
        old_refresh_jti = await _get_active(user_id, "refresh")
        await _add_to_blacklist(user_id, old_access_jti, old_refresh_jti)
        await redis_client.delete(
            f"{TOKEN_ACTIVE_ACCESS_PREFIX}:{user_id}",
            f"{TOKEN_ACTIVE_REFRESH_PREFIX}:{user_id}",
        )
    except HTTPException:
        logger.exception("撤销用户 token 失败（Redis 不可用）user_id=%s", user_id)
    except Exception:
        logger.exception("撤销用户 token 失败 user_id=%s", user_id)


# ── 校验 ──────────────────────────────────────────────────────────────

async def decode_token(token: str) -> Dict[str, Any]:
    try:
        return await decode_jwt(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


def _resolve_user_id(payload: Dict[str, Any]) -> int:
    user_id_str = payload.get("sub")
    if user_id_str is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    try:
        return int(user_id_str)
    except (ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid token")


async def check_token_valid(user_id: int, payload: dict, db: AsyncSession) -> None:
    """
    校验规则：
    1. jti 在黑名单中 -> 已撤销
    2. 该类型的 active jti 与 payload.jti 不一致（含缺失）-> 已被轮换顶替 / 会话丢失
    3. DB token_version 与 payload.tv 不一致 -> 用户版本已变（改角色/删号/刷新），
       即使 Redis 丢数据也不会让已撤销 token 复活（撤销不依赖 Redis）
    三条命中任意一条即 401。
    """
    jti = payload.get("jti")
    token_type = payload.get("type")

    if await _in_blacklist(user_id, jti):
        raise HTTPException(status_code=401, detail="Token has been revoked")

    active_jti = await _get_active(user_id, token_type)
    if active_jti is None or jti != active_jti:
        raise HTTPException(status_code=401, detail="Token has been replaced by a new token")

    from crud.user import get_token_version
    db_version = await get_token_version(db, user_id)
    if db_version is None or payload.get("tv") != db_version:
        raise HTTPException(status_code=401, detail="Token has been revoked")


async def get_current_user(
    authorization: str = Header(default=None),
    db: AsyncSession = Depends(get_db)
):

    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Invalid Authorization header, expected 'Bearer <token>'"
        )
    token = parts[1]

    payload = await decode_token(token)

    if payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="Invalid token type, please use access token")

    user_id = _resolve_user_id(payload)
    await check_token_valid(user_id, payload, db)

    user = await _load_user(db, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")

    return user


async def _load_user(db: AsyncSession, user_id: int):
    """鉴权热路径的用户加载：先读 Redis 快照，未命中回源 DB 并回填缓存。"""
    from crud.user import get_user_by_id
    from utils.user_snapshot import get_cached_user, cache_user

    user = await get_cached_user(user_id)
    if user is None:
        user = await get_user_by_id(db, user_id)
        if user is not None:
            await cache_user(user)
    if user is not None and not user.is_active:
        raise HTTPException(status_code=403, detail="账号已被禁用")
    return user


async def verify_refresh_token(token: str, db: AsyncSession) -> Any:

    payload = await decode_token(token)

    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid token type, please use refresh token")

    user_id = _resolve_user_id(payload)
    await check_token_valid(user_id, payload, db)

    user = await _load_user(db, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")

    return user
