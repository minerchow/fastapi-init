from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete
from crud.helpers import apply_updates, paged_query
from models.article import Article
from models.user import User
from models.role import user_role
from models.role import Role
from schemas.user import UserCreate
from utils.business_exception import BusinessException
from utils.error_codes import ErrorCode
from utils.security import get_hash_password_async
from utils.user_snapshot import invalidate_user_snapshot


async def get_users(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 10
) -> tuple[list[User], int]:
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


async def create_user(db: AsyncSession, user_data: UserCreate) -> User:
    hashed_password = await get_hash_password_async(user_data.password)
    user = User(username=user_data.username, password=hashed_password)
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user


async def update_user_roles(db: AsyncSession, user: User, role_ids: list[int]) -> User:
    """更新用户的角色关联"""
    roles = []
    if role_ids:
        query = select(Role).where(Role.id.in_(role_ids), Role.is_deleted == False)
        result = await db.execute(query)
        roles = list(result.scalars().all())
        if len(roles) != len(role_ids):
            found_ids = {r.id for r in roles}
            missing = [rid for rid in role_ids if rid not in found_ids]
            raise BusinessException(
                ErrorCode.PARAM_INVALID, message=f"以下角色不存在: {missing}"
            )
    user.roles = roles
    await db.flush()
    await db.refresh(user)
    await invalidate_user_snapshot(user.id)
    return user


async def soft_delete_user(db: AsyncSession, user: User) -> User:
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
    await invalidate_user_snapshot(user.id)
    return user
