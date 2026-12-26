from __future__ import annotations

from typing import Optional, TYPE_CHECKING
from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from utils.auth import get_current_user
from config.db_conf import get_db

if TYPE_CHECKING:
    from models.user import User


# ==================== 权限码常量 ====================

# 预置角色：init_rbac.py 按名字查找并复活，禁止改名/删除（见 #35）
PRESET_ROLE_NAMES = frozenset({"admin", "author", "user"})

ARTICLE_READ = "article:read"
ARTICLE_CREATE = "article:create"
ARTICLE_UPDATE = "article:update"
ARTICLE_UPDATE_OWN = "article:update:own"
ARTICLE_DELETE = "article:delete"
ARTICLE_DELETE_OWN = "article:delete:own"

USER_READ = "user:read"
USER_CREATE = "user:create"
USER_UPDATE = "user:update"
USER_DELETE = "user:delete"
USER_ASSIGN_ROLE = "user:assign_role"

ROLE_READ = "role:read"
ROLE_CREATE = "role:create"
ROLE_UPDATE = "role:update"
ROLE_DELETE = "role:delete"

MENU_READ = "menu:read"
MENU_CREATE = "menu:create"
MENU_UPDATE = "menu:update"
MENU_DELETE = "menu:delete"


# ==================== 属主检查 ====================

def check_own_or_permission(user: "User", full_permission: str, owner_id: Optional[int]) -> None:
    """跨属主资源检查：拥有 full_permission 可操作任意资源，否则只能操作自己的。"""
    if owner_id == user.id or user.has_permission(full_permission):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="只能操作自己创建的资源"
    )


# ==================== 权限检查 ====================

def require_permission(permission_code: str):
    """
    基于权限的依赖注入（RBAC 新方案）

    使用方式:
        @router.post("/articles")
        async def create_article(user = Depends(require_permission("article:create"))):
            ...
    """
    def permission_checker(user: User = Depends(get_current_user)) -> User:
        if user.has_permission(permission_code):
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"需要 {permission_code} 权限"
        )
    return permission_checker


def require_any_permission(*permission_codes: str):
    """
    需要拥有任意一个指定权限

    使用方式:
        @router.delete("/items/{id}")
        async def delete_item(user = Depends(require_any_permission("article:delete", "admin:all"))):
            ...
    """
    def permission_checker(user: User = Depends(get_current_user)) -> User:
        if any(user.has_permission(code) for code in permission_codes):
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"需要以下权限之一: {', '.join(permission_codes)}"
        )
    return permission_checker


# ==================== 可选认证 ====================

async def get_current_user_optional(
    authorization: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """登录可选：自行解析 Authorization，缺失或无效时返回 None，而非 401。

    有效 token 时委托 get_current_user 完成 JWT/黑名单/token_version 校验。
    """
    if not authorization:
        return None
    try:
        return await get_current_user(authorization=authorization, db=db)
    except HTTPException:
        return None
