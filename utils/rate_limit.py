from fastapi import Depends, HTTPException, Request, status

from config.cache_config import redis_client


async def _get_client_ip(request: Request) -> str:
    # 优先取反向代理透传的真实 IP，避免 X-Forwarded-For 伪造时多级拼接
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(times: int, seconds: int, key_prefix: str):
    """Redis 固定窗口限流依赖工厂。

    按「前缀 + 客户端 IP」限流；Redis 不可用时 fail-open（放行），
    限流保护的是可用性，不应反过来把服务打挂（与认证凭证的 fail-closed 策略区分）。
    """

    async def _dependency(request: Request):
        client_ip = await _get_client_ip(request)
        key = f"rate_limit:{key_prefix}:{client_ip}"

        try:
            # 固定窗口：首次写入时设置过期时间
            pipe = redis_client.pipeline()
            pipe.incr(key)
            pipe.ttl(key)
            count, ttl = await pipe.execute()
            if count == 1 or ttl < 0:
                await redis_client.expire(key, seconds)
                ttl = seconds
        except Exception:
            return  # fail-open

        if count > times:
            retry_after = max(ttl, 1)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"请求过于频繁，请{retry_after}秒后重试",
                headers={"Retry-After": str(retry_after)},
            )

    return Depends(_dependency)
