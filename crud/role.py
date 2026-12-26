from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete as sa_delete
from crud.helpers import PageResult, apply_updates, paged_query
from models.base import archive_name
from models.role import Role, role_permission
from models.user import user_role, User
from models.permission import Permission
from schemas.role import RoleCreate, RoleUpdate
from schemas.permission import PermissionCreate, PermissionUpdate
from utils.business_exception import BusinessException
from utils.error_codes import ErrorCode
from utils.user_snapshot import defer_invalidate_user_snapshots


async def _bump_and_defer_invalidate_users(db: AsyncSession, user_ids) -> None:
    """角色/权限变更时自增受影响用户的 token_version 并登记提交后清快照，
    使权限回收立即生效且不依赖 Redis 缓存失效。"""
    ids = [uid for uid in user_ids if uid is not None]
    if not ids:
        return
    await db.execute(
        update(User).where(User.id.in_(ids)).values(token_version=User.token_version + 1)
    )
    defer_invalidate_user_snapshots(db, ids)


async def _invalidate_users_of_role(db: AsyncSession, role_id: int) -> None:
    """处理持有该角色的所有用户。"""
    result = await db.execute(select(user_role.c.user_id).where(user_role.c.role_id == role_id))
    await _bump_and_defer_invalidate_users(db, result.scalars().all())


async def _invalidate_users_of_permission(db: AsyncSession, permission_id: int) -> None:
    """处理持有该权限（经任意角色）的所有用户。"""
    query = (
        select(user_role.c.user_id)
        .join(role_permission, user_role.c.role_id == role_permission.c.role_id)
        .where(role_permission.c.permission_id == permission_id)
        .distinct()
    )
    result = await db.execute(query)
    await _bump_and_defer_invalidate_users(db, result.scalars().all())


async def get_role_by_id(db: AsyncSession, role_id: int) -> Role | None:
    query = select(Role).where(
        Role.id == role_id, Role.is_deleted == False
    )
    result = await db.execute(query)
    return result.scalars().unique().one_or_none()


async def get_role_by_name(db: AsyncSession, name: str) -> Role | None:
    query = select(Role).where(
        Role.name == name, Role.is_deleted == False
    )
    result = await db.execute(query)
    return result.scalars().unique().one_or_none()


async def get_roles(
    db: AsyncSession, page: int = 1, page_size: int = 10
) -> PageResult:
    stmt = select(Role).where(Role.is_deleted == False).order_by(Role.created_at.desc())
    return await paged_query(db, stmt, page, page_size)


async def get_all_roles(db: AsyncSession) -> list[Role]:
    query = select(Role).where(
        Role.is_deleted == False
    ).order_by(Role.created_at.desc())
    result = await db.execute(query)
    return list(result.scalars().unique().all())


async def _resolve_permissions(db: AsyncSession, permission_ids: list[int]) -> list[Permission]:
    unique_ids = list(dict.fromkeys(permission_ids))
    permissions = await get_permissions_by_ids(db, unique_ids)
    if len(permissions) != len(unique_ids):
        found_ids = {p.id for p in permissions}
        missing = [pid for pid in unique_ids if pid not in found_ids]
        raise BusinessException(
            ErrorCode.PARAM_INVALID, message=f"以下权限不存在: {missing}"
        )
    return permissions


async def create_role(db: AsyncSession, role_data: RoleCreate) -> Role:
    role = Role(name=role_data.name, description=role_data.description)
    db.add(role)
    await db.flush()

    # 关联权限
    if role_data.permission_ids:
        role.permissions = await _resolve_permissions(db, role_data.permission_ids)
        await db.flush()

    await db.refresh(role)
    return role


async def update_role(db: AsyncSession, role: Role, role_data: RoleUpdate) -> Role:
    apply_updates(role, role_data, exclude={"permission_ids"})

    # 更新权限关联
    if role_data.permission_ids is not None:
        role.permissions = await _resolve_permissions(db, role_data.permission_ids)

    await db.flush()
    await db.refresh(role)
    await _invalidate_users_of_role(db, role.id)
    return role


async def delete_role(db: AsyncSession, role: Role) -> Role:
    # 仍被用户引用时显式拒绝（可数出人数），并清理 role_permission 残留行
    used = await db.execute(
        select(func.count(user_role.c.user_id)).where(user_role.c.role_id == role.id)
    )
    if (used.scalar_one()) > 0:
        raise BusinessException(ErrorCode.ROLE_IN_USE)
    await db.execute(sa_delete(role_permission).where(role_permission.c.role_id == role.id))
    role.name = archive_name(role.name, role.id, max_length=100)
    role.is_deleted = True
    await db.flush()
    await db.refresh(role)
    await _invalidate_users_of_role(db, role.id)
    return role


# --- Permission CRUD ---

async def get_permission_by_id(db: AsyncSession, permission_id: int) -> Permission | None:
    query = select(Permission).where(
        Permission.id == permission_id, Permission.is_deleted == False
    )
    result = await db.execute(query)
    return result.scalars().one_or_none()


async def get_permission_by_code(db: AsyncSession, code: str) -> Permission | None:
    query = select(Permission).where(
        Permission.code == code, Permission.is_deleted == False
    )
    result = await db.execute(query)
    return result.scalars().one_or_none()


async def get_permissions_by_ids(db: AsyncSession, ids: list[int]) -> list[Permission]:
    query = select(Permission).where(
        Permission.id.in_(ids), Permission.is_deleted == False
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_permissions(
    db: AsyncSession, page: int = 1, page_size: int = 10
) -> PageResult:
    stmt = select(Permission).where(Permission.is_deleted == False).order_by(Permission.created_at.desc())
    return await paged_query(db, stmt, page, page_size)


async def get_all_permissions(db: AsyncSession) -> list[Permission]:
    query = select(Permission).where(
        Permission.is_deleted == False
    ).order_by(Permission.created_at.desc())
    result = await db.execute(query)
    return list(result.scalars().all())


async def create_permission(db: AsyncSession, permission_data: "PermissionCreate") -> Permission:
    permission = Permission(
        code=permission_data.code,
        name=permission_data.name,
        description=permission_data.description,
    )
    db.add(permission)
    await db.flush()
    await db.refresh(permission)
    return permission


async def update_permission(db: AsyncSession, permission: Permission, permission_data: "PermissionUpdate") -> Permission:
    apply_updates(permission, permission_data)
    await db.flush()
    await db.refresh(permission)
    await _invalidate_users_of_permission(db, permission.id)
    return permission


async def delete_permission(db: AsyncSession, permission: Permission) -> Permission:
    # 仍被角色引用（或绑定到菜单）时显式拒绝，靠 secondaryjoin 遮蔽只会让关联表膨胀
    used_by_roles = await db.execute(
        select(func.count(role_permission.c.role_id)).where(
            role_permission.c.permission_id == permission.id
        )
    )
    if (used_by_roles.scalar_one()) > 0:
        raise BusinessException(
            ErrorCode.OPERATION_NOT_ALLOWED, message="权限仍被角色引用，无法删除"
        )
    permission.code = archive_name(permission.code, permission.id, max_length=150)
    permission.is_deleted = True
    await db.flush()
    await db.refresh(permission)
    await _invalidate_users_of_permission(db, permission.id)
    return permission
