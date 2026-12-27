"""
Where the length of a meeting agreed by email comes from

Revision ID: 0077
Revises: 0076
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0077"
down_revision: str | None = "0076"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "mail_meetings"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("length_from", sa.Text(), server_default="said", nullable=False))
    rule = "length_from IN ('said', 'usual', 'default')"
    op.create_check_constraint(op.f(f"ck_{TABLE}_length_from"), TABLE, rule)


def downgrade() -> None:
    op.drop_column(TABLE, "length_from")
