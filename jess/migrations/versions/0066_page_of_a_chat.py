"""
The page of the brain a chat was opened on

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chats", sa.Column("page", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("chats", "page")
