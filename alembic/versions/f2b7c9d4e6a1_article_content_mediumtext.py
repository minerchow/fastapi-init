"""article_content_mediumtext

Revision ID: f2b7c9d4e6a1
Revises: c4e8b1a2f3d6
Create Date: 2026-12-26 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = 'f2b7c9d4e6a1'
down_revision: Union[str, Sequence[str], None] = 'c4e8b1a2f3d6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        'article',
        'content',
        existing_type=sa.Text(),
        type_=mysql.MEDIUMTEXT(),
        existing_nullable=True,
    )


def downgrade() -> None:
    op.alter_column(
        'article',
        'content',
        existing_type=mysql.MEDIUMTEXT(),
        type_=sa.Text(),
        existing_nullable=True,
    )
