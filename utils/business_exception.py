"""业务异常定义。

与 ``fastapi.HTTPException`` 的区别：
- ``HTTPException`` 的 HTTP status 与响应体 code 绑定，表达传输层/接口层错误
- ``BusinessException`` 的 HTTP status 默认 200，业务结果由响应体 ``code`` 表达

业务层只关心 ``code``，无需再区分 4xx/5xx。
"""
from utils.error_codes import get_message


class BusinessException(Exception):
    """业务异常：HTTP 状态码保持系统级语义（默认 200），业务结果由 body.code 表达。"""

    def __init__(
        self,
        code: int,
        message: str | None = None,
        data=None,
        http_status: int = 200,
    ) -> None:
        if isinstance(code, bool) or not isinstance(code, int):
            raise TypeError("BusinessException.code 必须是 int 或 ErrorCode")
        self.code: int = int(code)
        self.message: str = message or get_message(self.code)
        self.data = data
        self.http_status = http_status
        super().__init__(self.message)

    def __repr__(self) -> str:
        return f"<BusinessException code={self.code} message='{self.message}'>"
