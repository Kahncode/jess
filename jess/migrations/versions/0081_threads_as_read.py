"""
How many emails a thread gone through had, and when the first and the last came

Revision ID: 0081
Revises: 0080
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0081"
down_revision: str | None = "0080"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "source_reviews"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("thread_emails", sa.Integer(), nullable=True))
    op.add_column(TABLE, sa.Column("thread_first_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLE, sa.Column("thread_last_at", sa.DateTime(timezone=True), nullable=True))
    rule = "num_nulls(thread_emails, thread_first_at, thread_last_at) IN (0, 3)"
    op.create_check_constraint(op.f(f"ck_{TABLE}_thread_read"), TABLE, rule)


def downgrade() -> None:
    op.drop_constraint(op.f(f"ck_{TABLE}_thread_read"), TABLE, type_="check")
    for column in ("thread_last_at", "thread_first_at", "thread_emails"):
        op.drop_column(TABLE, column)
