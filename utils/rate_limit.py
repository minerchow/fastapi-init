import logging
import os
from fastapi import Depends, HTTPException, Request, status

from config.cache_config import redis_client

logger = logging.getLogger(__name__)

# 原子化固定窗口计数：INCR 与首次 EXPIRE 在同一 Lua 脚本内执行，
# 避免进程在两次命令之间挂掉导致 key 永不过期。
_INCR_AND_EXPIRE_LUA = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return {count, redis.call('TTL', KEYS[1])}
"""


def _trusted_proxies() -> set[str]:
    return {ip.strip() for ip in os.getenv("TRUSTED_PROXIES", "").split(",") if ip.strip()}


def _get_client_ip(request: Request) -> str:
    """仅当直连来源是可信代理时才采信 X-Forwarded-For，否则忽略该头防伪造绕过。"""
    peer = request.client.host if request.client else "unknown"
    if peer in _trusted_proxies():
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip() or peer
    return peer


def _threshold(key_prefix: str, default_times: int, default_seconds: int) -> tuple[int, int]:
    prefix = key_prefix.upper()
    times = int(os.getenv(f"RATE_LIMIT_{prefix}_TIMES", default_times))
    seconds = int(os.getenv(f"RATE_LIMIT_{prefix}_SECONDS", default_seconds))
    return times, seconds


def rate_limit(
    times: int,
    seconds: int,
    key_prefix: str,
    body_field: str | None = None,
):
    """Redis 固定窗口限流依赖工厂。

    - 按「前缀 + 客户端 IP」限流；body_field 不为空时叠加请求体该字段维度（如登录用户名）。
    - 阈值可由 env RATE_LIMIT_<PREFIX>_TIMES / _SECONDS 覆盖。
    - Redis 不可用时 fail-open（放行），限流保护可用性，不应反过来把服务打挂。
    """
    async def _dependency(request: Request):
        limit_times, limit_seconds = _threshold(key_prefix, times, seconds)
        client_ip = _get_client_ip(request)
        keys = [f"rate_limit:{key_prefix}:ip:{client_ip}"]

        if body_field:
            try:
                body = await request.json()
                value = body.get(body_field) if isinstance(body, dict) else None
                if isinstance(value, str) and value.strip():
                    keys.append(f"rate_limit:{key_prefix}:{body_field}:{value.strip()}")
            except Exception:
                pass

        try:
            for key in keys:
                count, ttl = await redis_client.eval(_INCR_AND_EXPIRE_LUA, 1, key, limit_seconds)
                if count > limit_times:
                    retry_after = max(int(ttl), 1) if int(ttl) >= 0 else limit_seconds
                    logger.warning(
                        "限流命中 %s %s count=%s limit=%s retry_after=%s",
                        request.method, request.url.path, count, limit_times, retry_after,
                    )
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"请求过于频繁，请{retry_after}秒后重试",
                        headers={"Retry-After": str(retry_after)},
                    )
        except HTTPException:
            raise
        except Exception:
            return  # fail-open

    return Depends(_dependency)
