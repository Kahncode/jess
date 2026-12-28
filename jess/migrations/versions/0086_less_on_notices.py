"""
"Less of this" on a notification shown in the app: which ones it is said of

Revision ID: 0086
Revises: 0085
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0086"
down_revision: str | None = "0085"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    ids = postgresql.ARRAY(sa.Uuid())
    op.add_column("app_notices", sa.Column("less", ids, server_default=sa.text("'{}'"), nullable=False))


def downgrade() -> None:
    op.drop_column("app_notices", "less")
