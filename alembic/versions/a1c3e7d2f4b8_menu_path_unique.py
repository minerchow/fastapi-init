"""menu.path 唯一索引（配合删除时改名归档）

Revision ID: a1c3e7d2f4b8
Revises: 6b69cc6b49fc
Create Date: 2026-12-17 22:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'a1c3e7d2f4b8'
down_revision: Union[str, Sequence[str], None] = '6b69cc6b49fc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """先把已软删行的 path 改名归档（腾出唯一索引空间），再加唯一索引。

    历史上软删行与活跃行可能同 path，直接加索引会撞重复；
    归档格式与 crud/menu.py delete_menu 保持一致：{path}@deleted:{id}。
    """
    op.execute(
        "UPDATE menu SET path = CONCAT(path, '@deleted:', id) "
        "WHERE is_deleted = 1 AND path NOT LIKE '%@deleted:%'"
    )
    op.create_unique_constraint('uq_menu_path', 'menu', ['path'])


def downgrade() -> None:
    op.drop_constraint('uq_menu_path', 'menu', type_='unique')
    # 归档名无法可靠还原，downgrade 不回滚改名
