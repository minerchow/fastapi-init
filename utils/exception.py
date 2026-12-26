import logging
import os
import traceback

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException

from utils.business_exception import BusinessException

logger = logging.getLogger(__name__)


def _debug_detail_enabled() -> bool:
    """仅 development 且显式开启 DEBUG 才把错误详情/堆栈放进响应体，防止生产误开泄漏。"""
    env = os.getenv("ENV", os.getenv("APP_ENV", "development"))
    debug = os.getenv("DEBUG", "false").lower() in ("1", "true", "yes")
    return env == "development" and debug


async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """统一处理 HTTPException（含路由层 404/405），透传 exc.headers（如 Retry-After）。"""
    if exc.status_code in (401, 403, 429):
        logger.warning(
            "HTTP %s %s %s: %s",
            exc.status_code, request.method, request.url.path, exc.detail,
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.status_code,
            "message": exc.detail,
            "data": None
        },
        headers=exc.headers,
    )


async def request_validation_exception_handler(request: Request, exc: RequestValidationError):
    """422 统一为 envelope，且只回显字段名与错误信息，不回显提交的原始 input（防密码回显）。"""
    errors = [
        {"field": ".".join(str(part) for part in err.get("loc", ())), "message": err.get("msg", "")}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "code": status.HTTP_422_UNPROCESSABLE_ENTITY,
            "message": "请求参数校验失败",
            "data": errors,
        },
    )


async def business_exception_handler(request: Request, exc: BusinessException):
    logger.warning(
        "BusinessException %s %s code=%s: %s",
        request.method, request.url.path, exc.code, exc.message,
    )
    return JSONResponse(
        status_code=exc.http_status,
        content={
            "code": exc.code,
            "message": exc.message,
            "data": jsonable_encoder(exc.data) if exc.data is not None else None
        }
    )


async def integrity_error_handler(request: Request, exc: IntegrityError):
    logger.warning("IntegrityError %s %s: %s", request.method, request.url.path, str(exc.orig))
    error_msg = str(exc.orig)

    if "Duplicate entry" in error_msg:
        detail = "数据已存在"
    elif "FOREIGN KEY" in error_msg:
        detail = "关联数据不存在"
    else:
        detail = "数据约束冲突，请检查输入"

    error_data = None
    if _debug_detail_enabled():
        error_data = {
            "error_type": "IntegrityError",
            "error_detail": error_msg,
            "path": str(request.url)
        }

    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "code": 400,
            "message": detail,
            "data": error_data
        }
    )


async def sqlalchemy_error_handler(request: Request, exc: SQLAlchemyError):
    logger.exception("SQLAlchemyError %s %s", request.method, request.url.path)
    error_data = None
    if _debug_detail_enabled():
        error_data = {
            "error_type": type(exc).__name__,
            "error_detail": str(exc),
            "traceback": traceback.format_exc(),
            "path": str(request.url)
        }

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "code": 500,
            "message": "数据库操作失败，请稍后重试",
            "data": error_data
        }
    )


async def general_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception %s %s", request.method, request.url.path)
    error_data = None
    if _debug_detail_enabled():
        error_data = {
            "error_type": type(exc).__name__,
            "error_detail": str(exc),
            "traceback": traceback.format_exc(),
            "path": str(request.url)
        }

    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "code": 500,
            "message": "服务器内部错误，请稍后重试",
            "data": error_data
        }
    )
