import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from config.db_conf import ENV
from routers import user_router, health_router, article_router, role_router, menu_router
from utils.response import success_response
from utils.exception_handlers import register_exception_handlers
from utils.logger import setup_logging
from utils.middleware import BodyLimitMiddleware, RequestContextMiddleware

setup_logging()


def _docs_enabled() -> bool:
    """生产默认关闭 /docs /redoc /openapi.json；非 development 需 ENABLE_DOCS=true 显式开启。"""
    if ENV == "development":
        return True
    return os.getenv("ENABLE_DOCS", "false").lower() in ("1", "true", "yes")


MAX_REQUEST_BODY_BYTES = int(os.getenv("MAX_REQUEST_BODY_BYTES", str(5 * 1024 * 1024)))


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    from config.db_conf import async_engine
    from config.cache_config import redis_client
    await async_engine.dispose()
    await redis_client.aclose()


_docs = _docs_enabled()
app = FastAPI(
    title="FastAPI Scaffold",
    description="A FastAPI scaffold project with SQLAlchemy, Redis, and more",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

register_exception_handlers(app)

# add_middleware 后加的更靠外层：RequestContext 最外层，保证所有响应带 request_id/安全头并记日志
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(BodyLimitMiddleware, max_bytes=MAX_REQUEST_BODY_BYTES)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestContextMiddleware)

app.include_router(health_router)
app.include_router(user_router)
app.include_router(article_router)
app.include_router(role_router)
app.include_router(menu_router)


@app.get("/")
async def root():
    return success_response(message="Hello FastAPI Scaffold")
