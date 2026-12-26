from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from config.db_conf import get_db, get_read_db
from models.user import User
from schemas.user import (
    UserCreate, UserResponse, UserLogin, LoginResponse, TokenData, RefreshTokenRequest,
    UserRoleUpdate, UserListResponse, AdminUserCreate, UserProfileUpdate,
    UserAdminUpdate, UserPasswordUpdate,
)
from crud.user import (
    get_user_by_username, create_user, get_user_by_id, get_users,
    update_user_roles, soft_delete_user, count_active_users_with_admin_role,
    bump_token_version, update_user_profile, change_user_password,
    admin_update_user, get_deleted_user_by_id, restore_user,
)
from utils.response import success_response
from utils.business_exception import BusinessException
from utils.error_codes import ErrorCode
from utils.auth import get_current_user, create_login_tokens, verify_refresh_token, rotate_tokens, revoke_user_tokens
from utils.security import verify_password_async, DUMMY_PASSWORD_HASH
from utils.permissions import (
    require_permission, USER_READ, USER_CREATE, USER_UPDATE, USER_DELETE, USER_ASSIGN_ROLE,
)
from utils.rate_limit import rate_limit

router = APIRouter(prefix="/api/users", tags=["users"])


@router.post("/register", dependencies=[rate_limit(times=5, seconds=60, key_prefix="register")])
async def register(user_data: UserCreate, db: AsyncSession = Depends(get_db)):
    if user_data.password != user_data.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="两次密码输入不一致"
        )

    existing_user = await get_user_by_username(db, user_data.username)
    if existing_user:
        raise BusinessException(ErrorCode.USER_ALREADY_EXISTS)
    new_user = await create_user(db, user_data)
    return success_response(
        message="注册成功",
        data=UserResponse.model_validate(new_user)
    )


@router.post("/login", dependencies=[rate_limit(times=10, seconds=60, key_prefix="login", body_field="username")])
async def login(login_data: UserLogin, db: AsyncSession = Depends(get_db)):
    user = await get_user_by_username(db, login_data.username)
    # 用户不存在时也对固定假哈希跑一次 verify，抹平时间侧信道（#36）
    if not user:
        await verify_password_async(login_data.password, DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误"
        )

    if not await verify_password_async(login_data.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误"
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="账号已被禁用"
        )

    tokens = await create_login_tokens(user.id, user.token_version)

    return success_response(
        message="登录成功",
        data=LoginResponse(
            user=UserResponse.model_validate(user),
            token=TokenData(**tokens)
        )
    )


@router.post("/refresh", dependencies=[rate_limit(times=30, seconds=60, key_prefix="refresh")])
async def refresh_token(
    request: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db)
):
    user = await verify_refresh_token(request.refresh_token, db)
    tokens = await rotate_tokens(user.id, request.refresh_token, db)

    return success_response(
        message="Token刷新成功",
        data=TokenData(**tokens)
    )


@router.get("/info")
async def get_user_info(user: User = Depends(get_current_user)):
    return success_response(
        message="获取用户信息成功",
        data=UserResponse.model_validate(user)
    )


@router.post("/logout")
async def logout(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    await bump_token_version(db, user.id)
    await revoke_user_tokens(user.id)
    return success_response(message="登出成功")


@router.put("/me")
async def update_my_profile(
    profile_data: UserProfileUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = await get_user_by_id(db, user.id)
    if not target:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    updated = await update_user_profile(db, target, profile_data)
    return success_response(
        message="更新个人资料成功",
        data=UserResponse.model_validate(updated)
    )


@router.put("/password", dependencies=[rate_limit(times=5, seconds=60, key_prefix="password")])
async def change_my_password(
    password_data: UserPasswordUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if password_data.new_password != password_data.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="两次新密码输入不一致"
        )
    # 鉴权可能命中 Redis 快照（不含 password），改密必须回源 DB 取权威记录
    target = await get_user_by_id(db, user.id)
    if not target:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    if not await verify_password_async(password_data.old_password, target.password):
        raise BusinessException(ErrorCode.PASSWORD_INCORRECT)
    await change_user_password(db, target, password_data.new_password)
    await revoke_user_tokens(user.id)
    return success_response(message="修改密码成功")


@router.post("")
async def admin_create_user(
    user_data: AdminUserCreate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_permission(USER_CREATE)),
):
    existing_user = await get_user_by_username(db, user_data.username)
    if existing_user:
        raise BusinessException(ErrorCode.USER_ALREADY_EXISTS)
    new_user = await create_user(db, user_data, role_ids=user_data.role_ids)
    return success_response(
        message="创建用户成功",
        data=UserResponse.model_validate(new_user)
    )


@router.get("")
async def list_users(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量"),
    db: AsyncSession = Depends(get_read_db),
    user: User = Depends(require_permission(USER_READ))
):
    result = await get_users(db, page, page_size)

    return success_response(
        message="获取用户列表成功",
        data=UserListResponse(
            items=[UserResponse.model_validate(u) for u in result.items],
            total=result.total,
            page=result.page,
            page_size=result.page_size,
            total_pages=result.total_pages
        ).model_dump()
    )


@router.get("/{user_id}")
async def get_user_detail(
    user_id: int,
    db: AsyncSession = Depends(get_read_db),
    user: User = Depends(require_permission(USER_READ))
):
    target_user = await get_user_by_id(db, user_id)
    if not target_user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return success_response(
        message="获取用户信息成功",
        data=UserResponse.model_validate(target_user)
    )


@router.put("/{user_id}/roles")
async def change_user_roles(
    user_id: int,
    role_data: UserRoleUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_permission(USER_ASSIGN_ROLE))
):
    user = await get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    if user.id == admin.id:
        raise BusinessException(
            ErrorCode.OPERATION_NOT_ALLOWED, message="不能修改自己的角色"
        )
    if user.has_role("admin"):
        from crud.role import get_role_by_name
        admin_role = await get_role_by_name(db, "admin")
        if admin_role and admin_role.id not in role_data.role_ids:
            if await count_active_users_with_admin_role(db) <= 1:
                raise BusinessException(
                    ErrorCode.OPERATION_NOT_ALLOWED, message="必须保留至少一个管理员"
                )

    updated_user = await update_user_roles(db, user, role_data.role_ids)
    return success_response(
        message="修改用户角色成功",
        data=UserResponse.model_validate(updated_user)
    )


@router.put("/{user_id}")
async def admin_update_existing_user(
    user_id: int,
    user_data: UserAdminUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_permission(USER_UPDATE)),
):
    user = await get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    disabling = user_data.is_active is False and user.is_active
    if disabling:
        if user.id == admin.id:
            raise BusinessException(
                ErrorCode.OPERATION_NOT_ALLOWED, message="不能封禁自己"
            )
        if user.has_role("admin") and await count_active_users_with_admin_role(db) <= 1:
            raise BusinessException(
                ErrorCode.OPERATION_NOT_ALLOWED, message="必须保留至少一个管理员"
            )
    updated = await admin_update_user(db, user, user_data)
    if disabling:
        await revoke_user_tokens(user.id)
    return success_response(
        message="更新用户成功",
        data=UserResponse.model_validate(updated)
    )


@router.post("/{user_id}/restore")
async def restore_deleted_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_permission(USER_UPDATE)),
):
    user = await get_deleted_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="已删除用户不存在")
    restored = await restore_user(db, user)
    return success_response(
        message="恢复用户成功",
        data=UserResponse.model_validate(restored)
    )


@router.delete("/{user_id}")
async def delete_user(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_permission(USER_DELETE))
):
    user = await get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    if user.id == admin.id:
        raise BusinessException(
            ErrorCode.OPERATION_NOT_ALLOWED, message="不能删除自己"
        )
    if user.has_role("admin") and await count_active_users_with_admin_role(db) <= 1:
        raise BusinessException(
            ErrorCode.OPERATION_NOT_ALLOWED, message="必须保留至少一个管理员"
        )

    await soft_delete_user(db, user)
    await revoke_user_tokens(user.id)
    return success_response(message="删除用户成功")
