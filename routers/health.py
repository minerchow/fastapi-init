from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from config.db_conf import AsyncSessionLocal
from config.cache_config import redis_client
from utils.response import success_response

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(deep: bool = False):
    """浅检查（默认）：不探依赖，给存活探针用，恒返回成功。

    deep=true：额外探测 DB（SELECT 1，只读连接）与 Redis（PING），
    任一依赖不可用返回 503，供监控告警。
    """
    if not deep:
        return success_response(message="服务正常运行")

    components = {}
    ok = True

    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
        components["db"] = "up"
    except Exception:
        components["db"] = "down"
        ok = False

    try:
        await redis_client.ping()
        components["redis"] = "up"
    except Exception:
        components["redis"] = "down"
        ok = False

    if not ok:
        raise HTTPException(status_code=503, detail=components)
    return success_response(message="服务正常运行", data=components)
