from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, func
from crud.helpers import PageResult, apply_updates, paged_query
from models.article import Article
from models.user import User
from models.role import user_role
from models.role import Role
from schemas.user import (
    UserCreate, UserAdminUpdate, UserProfileUpdate,
)
from utils.business_exception import BusinessException
from utils.error_codes import ErrorCode
from utils.security import get_hash_password_async
from models.base import archive_name
from utils.user_snapshot import defer_invalidate_user_snapshot


async def count_active_users_with_admin_role(db: AsyncSession) -> int:
    """统计仍持有 admin 角色且未软删的用户数，用于避免删掉最后一个管理员。"""
    result = await db.execute(
        select(func.count(func.distinct(user_role.c.user_id)))
        .join(User, User.id == user_role.c.user_id)
        .join(Role, Role.id == user_role.c.role_id)
        .where(User.is_deleted == False, Role.is_deleted == False, Role.name == "admin")
    )
    return result.scalar_one()


async def get_token_version(db: AsyncSession, user_id: int) -> int | None:
    """返回未删除用户的权威 token_version；用户不存在/已软删返回 None。"""
    result = await db.execute(
        select(User.token_version).where(User.id == user_id, User.is_deleted == False)
    )
    return result.scalar_one_or_none()


async def bump_token_version(db: AsyncSession, user_id: int) -> int:
    """自增 token_version 使该用户所有已签发 token 立即失效（不依赖 Redis），
    并登记提交后清理用户快照。"""
    await db.execute(
        update(User)
        .where(User.id == user_id)
        .values(token_version=User.token_version + 1)
    )
    await db.flush()
    new_version = await get_token_version(db, user_id)
    defer_invalidate_user_snapshot(db, user_id)
    return new_version


async def get_users(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 10
) -> PageResult:
    stmt = select(User).where(User.is_deleted == False).order_by(User.id.asc())
    return await paged_query(db, stmt, page, page_size)


async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    query = select(User).where(
        User.username == username, User.is_deleted == False
    )
    result = await db.execute(query)
    return result.scalars().unique().one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    query = select(User).where(
        User.id == user_id, User.is_deleted == False
    )
    result = await db.execute(query)
    return result.scalars().unique().one_or_none()


DEFAULT_ROLE_NAME = "user"


async def _get_default_role(db: AsyncSession) -> Role:
    role_result = await db.execute(
        select(Role).where(Role.name == DEFAULT_ROLE_NAME, Role.is_deleted == False)
    )
    default_role = role_result.scalars().unique().one_or_none()
    if not default_role:
        raise BusinessException(
            ErrorCode.ROLE_NOT_FOUND,
            message=f"默认角色 {DEFAULT_ROLE_NAME} 不存在，请先执行 scripts/init_rbac.py",
        )
    return default_role


async def _resolve_roles(db: AsyncSession, role_ids: list[int] | None) -> list[Role]:
    if not role_ids:
        return []
    unique_ids = list(dict.fromkeys(role_ids))
    query = select(Role).where(Role.id.in_(unique_ids), Role.is_deleted == False)
    result = await db.execute(query)
    roles = list(result.scalars().all())
    if len(roles) != len(unique_ids):
        found_ids = {r.id for r in roles}
        missing = [rid for rid in unique_ids if rid not in found_ids]
        raise BusinessException(
            ErrorCode.PARAM_INVALID, message=f"以下角色不存在: {missing}"
        )
    return roles


async def create_user(
    db: AsyncSession, user_data: UserCreate, role_ids: list[int] | None = None
) -> User:
    hashed_password = await get_hash_password_async(user_data.password)
    roles = (
        await _resolve_roles(db, role_ids)
        if role_ids is not None
        else [await _get_default_role(db)]
    )
    user = User(username=user_data.username, password=hashed_password)
    user.roles = roles
    db.add(user)
    await db.flush()
    return user


async def update_user_profile(db: AsyncSession, user: User, data: UserProfileUpdate) -> User:
    apply_updates(user, data)
    await db.flush()
    await db.refresh(user)
    return user


async def change_user_password(db: AsyncSession, user: User, new_password: str) -> User:
    user.password = await get_hash_password_async(new_password)
    await db.flush()
    await db.refresh(user)
    await bump_token_version(db, user.id)
    return user


async def admin_update_user(db: AsyncSession, user: User, data: UserAdminUpdate) -> User:
    active_changed = "is_active" in data.model_fields_set and data.is_active != user.is_active
    apply_updates(user, data)
    await db.flush()
    await db.refresh(user)
    if active_changed:
        await bump_token_version(db, user.id)
    return user


async def update_user_roles(db: AsyncSession, user: User, role_ids: list[int]) -> User:
    """更新用户的角色关联"""
    user.roles = await _resolve_roles(db, role_ids)
    await db.flush()
    await db.refresh(user)
    await bump_token_version(db, user.id)
    return user


async def soft_delete_user(db: AsyncSession, user: User) -> User:
    # 改名归档，腾出 username 给「删除后重建同名用户」，与 menu.path / role.name 一致
    user.username = archive_name(user.username, user.id, max_length=100)
    user.is_deleted = True
    await db.execute(
        update(Article)
        .where(Article.user_id == user.id, Article.is_deleted == False)
        .values(is_deleted=True)
    )
    # 清掉 user_role 关联行，避免关联表持续膨胀（复活用户需重新绑角色）
    await db.execute(delete(user_role).where(user_role.c.user_id == user.id))
    await db.flush()
    await db.refresh(user)
    await bump_token_version(db, user.id)
    return user


async def get_deleted_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    query = select(User).where(User.id == user_id, User.is_deleted == True)
    result = await db.execute(query)
    return result.scalars().unique().one_or_none()


async def restore_user(db: AsyncSession, user: User) -> User:
    """恢复软删用户：还原归档用户名、启用账号并补绑默认角色。

    级联软删的文章不随账号恢复（属主内容，避免批量翻出历史内容）。
    """
    original = user.username.rsplit("@deleted:", 1)[0]
    existing = await get_user_by_username(db, original)
    if existing:
        raise BusinessException(ErrorCode.USER_ALREADY_EXISTS)
    user.username = original
    user.is_deleted = False
    user.is_active = True
    if not user.roles:
        user.roles = [await _get_default_role(db)]
    await db.flush()
    await db.refresh(user)
    await bump_token_version(db, user.id)
    return user
