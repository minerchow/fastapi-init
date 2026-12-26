"""Loguru 日志配置中心。

- setup_logging(): 按环境配置控制台 + 文件（轮转/保留/压缩）日志
- InterceptHandler: 将标准 logging 记录桥接到 loguru，
  使现有 logging.getLogger(__name__) 调用无需改动即可走 loguru
"""
import inspect
import logging
import os
import sys
from contextvars import ContextVar
from pathlib import Path

from loguru import logger

# 项目根目录锚定 LOG_DIR，避免相对当前工作目录导致日志写到别处
BASE_DIR = Path(__file__).resolve().parent.parent
_log_dir_setting = Path(os.getenv("LOG_DIR", "logs"))
LOG_DIR = _log_dir_setting if _log_dir_setting.is_absolute() else BASE_DIR / _log_dir_setting

# 请求级上下文：中间件写入，loguru patcher 注入每条日志
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class InterceptHandler(logging.Handler):
    """标准 logging -> loguru 桥接，保留原始调用栈帧。"""

    def emit(self, record: logging.LogRecord) -> None:
        # 找到应用代码的真正调用帧（跳过 logging 内部帧）
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        frame, depth = inspect.currentframe(), 0
        while frame and (depth == 0 or frame.f_code.co_filename == logging.__file__):
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(
            level, record.getMessage()
        )


def _inject_request_id(record) -> None:
    record["extra"].setdefault("request_id", request_id_var.get("-"))


def setup_logging() -> None:
    app_env = os.getenv("APP_ENV", "development")
    debug_mode = os.getenv("DEBUG", "false").lower() in ("1", "true", "yes")
    level = "DEBUG" if debug_mode else "INFO"

    # 移除 loguru 默认 handler，并统一注入 request_id
    logger.remove()
    logger.configure(patcher=_inject_request_id)

    # ── 控制台 ──
    if app_env == "development":
        logger.add(
            sys.stderr,
            level=level,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
                "<level>{level: <8}</level> | "
                "<magenta>{extra[request_id]}</magenta> | "
                "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> "
                "- <level>{message}</level>"
            ),
            backtrace=True,
            diagnose=debug_mode,
        )
    else:
        # 生产环境 JSON 结构化输出
        logger.add(sys.stderr, level=level, serialize=True, backtrace=False, diagnose=False)

    # ── 文件 sink：仅非 development 环境 ──
    # 开发环境用 uvicorn --reload，父子两个进程都会执行 setup_logging 并持有同一个
    # app.log；Windows 不允许重命名被打开的文件，每日轮转(os.rename)必然 WinError 32。
    # 因此开发环境只保留控制台 sink，文件日志交给生产/测试环境。
    if app_env != "development":
        LOG_DIR.mkdir(exist_ok=True)

        # ── 全量文件：每日轮转 ──
        logger.add(
            LOG_DIR / "app.log",
            level=level,
            rotation="00:00",
            retention="30 days",
            compression="zip",
            encoding="utf-8",
            enqueue=True,
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {extra[request_id]} | "
                   "{name}:{function}:{line} - {message}",
            backtrace=True,
            diagnose=False,
        )

        # ── 错误文件：仅 ERROR 及以上 ──
        logger.add(
            LOG_DIR / "error.log",
            level="ERROR",
            rotation="00:00",
            retention="30 days",
            compression="zip",
            encoding="utf-8",
            enqueue=True,
            format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {extra[request_id]} | "
                   "{name}:{function}:{line} - {message}",
            backtrace=True,
            diagnose=False,
        )

    # ── 拦截标准 logging（含 uvicorn / sqlalchemy 等） ──
    intercept = InterceptHandler()
    logging.basicConfig(handlers=[intercept], level=level, force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access",
                 "sqlalchemy.engine", "alembic"):
        logging.getLogger(name).handlers = [intercept]
        logging.getLogger(name).propagate = False
