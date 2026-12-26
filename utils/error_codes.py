"""业务错误码集中定义。

分段约定：
- 1xxxx 通用
- 2xxxx 认证 / 授权
- 3xxxx 用户
- 4xxxx 业务资源

注意：业务码不复用 HTTP 状态码区间（200~599），``SUCCESS = 200`` 仅用于与
``utils.response.success_response`` 的既有约定保持一致。
"""
from enum import IntEnum


class ErrorCode(IntEnum):
    # 只保留实际 raise 的业务码；认证/权限/404 等传输层错误走 HTTPException，不占业务码
    # ---- 通用 1xxxx ----
    PARAM_INVALID = 10001
    OPERATION_NOT_ALLOWED = 10003
    DATA_CONFLICT = 10004

    # ---- 用户 3xxxx ----
    USER_ALREADY_EXISTS = 30002
    PASSWORD_INCORRECT = 30003

    # ---- 业务资源 4xxxx ----
    ROLE_NOT_FOUND = 40002
    MENU_HAS_CHILDREN = 40004
    ROLE_ALREADY_EXISTS = 40005
    PERMISSION_ALREADY_EXISTS = 40006
    ROLE_IN_USE = 40008
    MENU_PARENT_INVALID = 40009


_DEFAULT_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.PARAM_INVALID: "参数不合法",
    ErrorCode.OPERATION_NOT_ALLOWED: "操作不被允许",
    ErrorCode.DATA_CONFLICT: "数据冲突",
    ErrorCode.USER_ALREADY_EXISTS: "用户已存在",
    ErrorCode.PASSWORD_INCORRECT: "用户名或密码错误",
    ErrorCode.ROLE_NOT_FOUND: "角色不存在",
    ErrorCode.MENU_HAS_CHILDREN: "菜单下存在子菜单，无法删除",
    ErrorCode.ROLE_ALREADY_EXISTS: "角色名已存在",
    ErrorCode.PERMISSION_ALREADY_EXISTS: "权限编码已存在",
    ErrorCode.ROLE_IN_USE: "角色仍被用户使用，无法删除",
    ErrorCode.MENU_PARENT_INVALID: "上级菜单不合法",
}


def get_message(code: int) -> str:
    """取业务码默认文案；未登记的码返回兜底文案。"""
    try:
        return _DEFAULT_MESSAGES[ErrorCode(code)]
    except ValueError:
        return "操作失败"
