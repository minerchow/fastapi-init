import os
import json
import logging
from typing import Any
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# Redis 故障策略：缓存一律 fail-open（异常吞掉、返回 None/False 放行回源）。
# 认证凭证类操作必须 fail-closed，见 utils/auth.py 与 AGENTS.md「鉴权」。

# 根据 APP_ENV 加载对应的 .env 文件
app_env = os.getenv("APP_ENV", "development")
env_file = f".env.{app_env}" if app_env != "development" else ".env"
load_dotenv(env_file)

ENV = os.getenv("ENV", app_env)

REDIS_CONFIG = {
    "development": {
        "host": os.getenv("REDIS_HOST", "localhost"),
        "port": int(os.getenv("REDIS_PORT", 6379)),
        "db": int(os.getenv("REDIS_DB", 0)),
        "password": os.getenv("REDIS_PASSWORD", ""),
    },
    "test": {
        "host": os.getenv("REDIS_HOST", "localhost"),
        "port": int(os.getenv("REDIS_PORT", 6379)),
        "db": int(os.getenv("REDIS_DB", 1)),
        "password": os.getenv("REDIS_PASSWORD", ""),
    },
    "production": {
        "host": os.getenv("REDIS_HOST", ""),
        "port": int(os.getenv("REDIS_PORT", 6379)),
        "db": int(os.getenv("REDIS_DB", 0)),
        "password": os.getenv("REDIS_PASSWORD", ""),
    },
}

redis_config = REDIS_CONFIG.get(ENV, REDIS_CONFIG["development"])

import redis.asyncio as redis

redis_client = redis.Redis(
    host=redis_config["host"],
    port=redis_config["port"],
    db=redis_config["db"],
    password=redis_config["password"] if redis_config["password"] else None,
    decode_responses=True,
    socket_timeout=2,
    socket_connect_timeout=2,
    retry_on_timeout=False,
)


async def get_cache(key: str):
    try:
        return await redis_client.get(key)
    except Exception as e:
        logger.exception("获取缓存失败 key=%s", key)
        return None


async def get_json_cache(key: str):
    try:
        data = await redis_client.get(key)
        if data:
            return json.loads(data)
        return None
    except Exception as e:
        logger.exception("获取 JSON 缓存失败 key=%s", key)
        return None


async def set_cache(key: str, value: Any, expire: int = 3600):
    try:
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        await redis_client.setex(key, expire, value)
        return True
    except Exception as e:
        logger.exception("设置缓存失败 key=%s", key)
        return False


async def delete_cache(key: str):
    try:
        await redis_client.delete(key)
        return True
    except Exception as e:
        logger.exception("删除缓存失败 key=%s", key)
        return False
