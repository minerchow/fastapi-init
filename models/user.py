from datetime import datetime
from typing import Optional, List

from sqlalchemy import Integer, String, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import Base
from models.role import user_role


class User(Base):
    __tablename__ = 'user'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # 不加 DB 唯一约束：软删除会让「删除后重建同名用户」撞唯一索引，
    # 唯一性由 routers/user.py 预查询（过滤 is_deleted == False）保证。
    username: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    password: Mapped[str] = mapped_column(String(255), nullable=False)
    nickname: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    avatar: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # 多对多：用户-角色。secondaryjoin 过滤软删除角色，防止已删角色继续授予权限。
    # 注：整体替换 roles 时，已软删角色残留的 user_role 旧行不会被清理，但被过滤条件遮蔽，无权限影响。
    # 关系加载策略统一约定：selectin 声明在模型上，读路径不再叠加 joinedload（见 AGENTS.md）。
    roles: Mapped[List["Role"]] = relationship(
        "Role",
        secondary=user_role,
        primaryjoin="User.id == user_role.c.user_id",
        secondaryjoin="and_(Role.id == user_role.c.role_id, Role.is_deleted == False)",
        backref="users",
        lazy="selectin",
    )

    def has_role(self, role_name: str) -> bool:
        """检查用户是否拥有指定角色"""
        return any(r.name == role_name for r in self.roles)

    def has_permission(self, permission_code: str) -> bool:
        """检查用户是否拥有指定权限"""
        for role in self.roles:
            for perm in role.permissions:
                if perm.code == permission_code:
                    return True
        return False

    def get_role_names(self) -> list[str]:
        """获取用户所有角色名"""
        return [r.name for r in self.roles]

    def __repr__(self):
        return f"<User(id={self.id}, username='{self.username}', roles={[r.name for r in self.roles]})>"
