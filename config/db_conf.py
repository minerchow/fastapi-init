import inspect
import logging
import os
from dotenv import load_dotenv
from fastapi import Request
from sqlalchemy import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession, create_async_engine

logger = logging.getLogger(__name__)

# 根据 APP_ENV 加载对应的 .env 文件
app_env = os.getenv("APP_ENV", "development")
env_file = f".env.{app_env}" if app_env != "development" else ".env"
load_dotenv(env_file)

ENV = os.getenv("ENV", app_env)

DB_CONFIG = {
    "development": {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", 3306)),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME", "app_db")
    },
    "test": {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", 3306)),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME", "app_db_test")
    },
    "production": {
        "host": os.getenv("DB_HOST", ""),
        "port": int(os.getenv("DB_PORT", 3306)),
        "user": os.getenv("DB_USER", ""),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME", "app_db")
    }
}

db_config = DB_CONFIG.get(ENV, DB_CONFIG["development"])
# URL.create 自动转义用户名/密码里的 @ : % 等特殊字符，避免 f-string 拼连接串失效
ASYNC_DATABASE_URL = URL.create(
    "mysql+aiomysql",
    username=db_config["user"],
    password=db_config["password"] or None,
    host=db_config["host"],
    port=db_config["port"],
    database=db_config["database"],
    query={"charset": "utf8mb4"},
)

DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "10"))
DB_MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "20"))
DB_POOL_RECYCLE = int(os.getenv("DB_POOL_RECYCLE", "3600"))

async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=(ENV == "development"),
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_pre_ping=True,
    pool_recycle=DB_POOL_RECYCLE
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)


async def _run_post_commit_hooks(session: AsyncSession) -> None:
    """提交成功后执行会话登记的回调（如缓存失效），失败只记日志不影响已提交的事务。"""
    for hook in session.info.pop("_post_commit_hooks", []):
        try:
            result = hook()
            if inspect.isawaitable(result):
                await result
        except Exception:
            logger.exception("post-commit hook 执行失败")


def add_post_commit_hook(db: AsyncSession, hook) -> None:
    """登记一个在 get_db 成功 commit 之后执行的回调（sync 或 async）。"""
    db.info.setdefault("_post_commit_hooks", []).append(hook)


async def get_db(request: Request):
    """单次请求共享的会话依赖：GET/HEAD/OPTIONS 只读不提交，其余方法 commit + 提交后回调。

    鉴权（get_current_user）与路由共用这一个依赖对象，FastAPI 按 callable 缓存，
    一次请求只开一个 session（#39）；纯 GET 也不开写事务（#9）。
    """
    read_only = request.method in ("GET", "HEAD", "OPTIONS")
    async with AsyncSessionLocal() as session:
        try:
            yield session
            if not read_only:
                await session.commit()
        except Exception:
            await session.rollback()
            raise
        else:
            if not read_only:
                await _run_post_commit_hooks(session)
        finally:
            await session.close()


get_read_db = get_db
