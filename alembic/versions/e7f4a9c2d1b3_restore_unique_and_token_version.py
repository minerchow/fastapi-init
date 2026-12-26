"""restore_unique_and_token_version

Revision ID: e7f4a9c2d1b3
Revises: a1c3e7d2f4b8
Create Date: 2026-12-26 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e7f4a9c2d1b3'
down_revision: Union[str, Sequence[str], None] = 'a1c3e7d2f4b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. 历史软删行先改名归档，腾出唯一索引空间（与运行时 archive_name 格式一致）
    op.execute(
        "UPDATE user SET username = CONCAT(username, '@deleted:', id) "
        "WHERE is_deleted = 1 AND username NOT LIKE '%@deleted:%'"
    )
    op.execute(
        "UPDATE role SET name = CONCAT(name, '@deleted:', id) "
        "WHERE is_deleted = 1 AND name NOT LIKE '%@deleted:%'"
    )
    op.execute(
        "UPDATE permission SET code = CONCAT(code, '@deleted:', id) "
        "WHERE is_deleted = 1 AND code NOT LIKE '%@deleted:%'"
    )

    # 2. 列宽留余量容纳归档后缀（输入长度仍由 schemas 限制）
    op.alter_column('user', 'username', existing_type=sa.String(50), type_=sa.String(100), nullable=False)
    op.alter_column('role', 'name', existing_type=sa.String(50), type_=sa.String(100), nullable=False)
    op.alter_column('permission', 'code', existing_type=sa.String(100), type_=sa.String(150), nullable=False)

    # 3. 恢复 user.username / role.name 唯一索引，拦住并发重名
    op.drop_index(op.f('ix_user_username'), table_name='user')
    op.create_unique_constraint('uq_user_username', 'user', ['username'])
    op.drop_index(op.f('ix_role_name'), table_name='role')
    op.create_unique_constraint('uq_role_name', 'role', ['name'])

    # 4. token_version：撤销不依赖 Redis，改角色/删号/刷新时自增
    op.add_column(
        'user',
        sa.Column('token_version', sa.Integer(), nullable=False, server_default='0'),
    )


def downgrade() -> None:
    op.drop_column('user', 'token_version')
    op.drop_constraint('uq_role_name', 'role', type_='unique')
    op.create_index(op.f('ix_role_name'), 'role', ['name'], unique=False)
    op.drop_constraint('uq_user_username', 'user', type_='unique')
    op.create_index(op.f('ix_user_username'), 'user', ['username'], unique=False)
    op.alter_column('permission', 'code', existing_type=sa.String(150), type_=sa.String(100), nullable=False)
    op.alter_column('role', 'name', existing_type=sa.String(100), type_=sa.String(50), nullable=False)
    op.alter_column('user', 'username', existing_type=sa.String(100), type_=sa.String(50), nullable=False)
