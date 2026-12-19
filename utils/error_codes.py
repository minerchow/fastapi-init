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
    SUCCESS = 200

    # ---- 通用 1xxxx ----
    COMMON_ERROR = 10000
    PARAM_INVALID = 10001
    RESOURCE_NOT_FOUND = 10002
    OPERATION_NOT_ALLOWED = 10003
    DATA_CONFLICT = 10004

    # ---- 认证 / 授权 2xxxx ----
    UNAUTHORIZED = 20001
    TOKEN_EXPIRED = 20002
    TOKEN_INVALID = 20003
    PERMISSION_DENIED = 20004

    # ---- 用户 3xxxx ----
    USER_NOT_FOUND = 30001
    USER_ALREADY_EXISTS = 30002
    PASSWORD_INCORRECT = 30003
    USER_DISABLED = 30004

    # ---- 业务资源 4xxxx ----
    ARTICLE_NOT_FOUND = 40001
    ROLE_NOT_FOUND = 40002
    MENU_NOT_FOUND = 40003
    MENU_HAS_CHILDREN = 40004
    ROLE_ALREADY_EXISTS = 40005
    PERMISSION_ALREADY_EXISTS = 40006
    PERMISSION_NOT_FOUND = 40007
    ROLE_IN_USE = 40008
    MENU_PARENT_INVALID = 40009


_DEFAULT_MESSAGES: dict[ErrorCode, str] = {
    ErrorCode.SUCCESS: "success",
    ErrorCode.COMMON_ERROR: "操作失败",
    ErrorCode.PARAM_INVALID: "参数不合法",
    ErrorCode.RESOURCE_NOT_FOUND: "资源不存在",
    ErrorCode.OPERATION_NOT_ALLOWED: "操作不被允许",
    ErrorCode.DATA_CONFLICT: "数据冲突",
    ErrorCode.UNAUTHORIZED: "未登录或登录凭证缺失",
    ErrorCode.TOKEN_EXPIRED: "登录已过期，请重新登录",
    ErrorCode.TOKEN_INVALID: "登录凭证无效",
    ErrorCode.PERMISSION_DENIED: "无权访问该资源",
    ErrorCode.USER_NOT_FOUND: "用户不存在",
    ErrorCode.USER_ALREADY_EXISTS: "用户已存在",
    ErrorCode.PASSWORD_INCORRECT: "用户名或密码错误",
    ErrorCode.USER_DISABLED: "账号已被禁用",
    ErrorCode.ARTICLE_NOT_FOUND: "文章不存在",
    ErrorCode.ROLE_NOT_FOUND: "角色不存在",
    ErrorCode.MENU_NOT_FOUND: "菜单不存在",
    ErrorCode.MENU_HAS_CHILDREN: "菜单下存在子菜单，无法删除",
    ErrorCode.ROLE_ALREADY_EXISTS: "角色名已存在",
    ErrorCode.PERMISSION_ALREADY_EXISTS: "权限编码已存在",
    ErrorCode.PERMISSION_NOT_FOUND: "权限不存在",
    ErrorCode.ROLE_IN_USE: "角色仍被用户使用，无法删除",
    ErrorCode.MENU_PARENT_INVALID: "上级菜单不合法",
}


def get_message(code: int) -> str:
    """取业务码默认文案；未登记的码返回兜底文案。"""
    try:
        return _DEFAULT_MESSAGES[ErrorCode(code)]
    except ValueError:
        return "操作失败"
