"""请求级中间件：请求 ID、访问日志、安全响应头、请求体大小上限。

纯 ASGI 实现，避免 BaseHTTPMiddleware 的流式响应/性能开销。
"""
import time
import uuid
from collections.abc import Awaitable, Callable

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from utils.logger import logger, request_id_var

_SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
}


class RequestContextMiddleware:
    """为每个 HTTP 请求生成/透传 X-Request-ID，补充安全响应头并记录访问日志。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        request_id = headers.get("x-request-id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(request_id)
        method = scope.get("method", "")
        path = scope.get("path", "")
        start = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                resp_headers = MutableHeaders(scope=message)
                resp_headers["X-Request-ID"] = request_id
                for name, value in _SECURITY_HEADERS.items():
                    if name not in resp_headers:
                        resp_headers[name] = value
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = (time.perf_counter() - start) * 1000
            log_level = "WARNING" if status_code in (401, 403, 429) or status_code >= 500 else "INFO"
            logger.log(
                log_level,
                "HTTP {} {} -> {} {:.1f}ms request_id={}",
                method, path, status_code, duration_ms, request_id,
            )
            request_id_var.reset(token)


class BodyLimitMiddleware:
    """限制请求体大小：优先看 Content-Length，缺失时累计实际接收字节。超限返回 413。"""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_bytes:
                    await self._send_413(send)
                    return
            except ValueError:
                pass

        received = 0
        exceeded = False
        sent_413 = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def send_wrapper(message: Message) -> None:
            nonlocal sent_413
            if exceeded:
                if message["type"] == "http.response.start" and not sent_413:
                    await self._send_413(send)
                    sent_413 = True
                return
            await send(message)

        await self.app(scope, limited_receive, send_wrapper)
        if exceeded and not sent_413:
            await self._send_413(send)

    async def _send_413(self, send: Callable[[Message], Awaitable[None]]) -> None:
        body = b'{"code":413,"message":"request body too large","data":null}'
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        })
        await send({"type": "http.response.body", "body": body})
