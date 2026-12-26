"""add_user_is_active

Revision ID: c4e8b1a2f3d6
Revises: e7f4a9c2d1b3
Create Date: 2026-12-26 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c4e8b1a2f3d6'
down_revision: Union[str, Sequence[str], None] = 'e7f4a9c2d1b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'user',
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1'),
    )


def downgrade() -> None:
    op.drop_column('user', 'is_active')
