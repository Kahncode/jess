"""
A series comes at one or more times of day, and each occurrence keeps the time its series gave it

Revision ID: 0089
Revises: 0088
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0089"
down_revision: str | None = "0088"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMES = "array_position(times, NULL) IS NULL AND cardinality(times) <= CASE kind WHEN 'schedule' THEN 24 ELSE 1 END"


def upgrade() -> None:
    op.execute("ALTER TABLE series ALTER COLUMN at TYPE time[] USING array_remove(ARRAY[at], NULL)")
    op.alter_column("series", "at", new_column_name="times", nullable=False)
    op.create_check_constraint(op.f("ck_series_times"), "series", TIMES)
    op.add_column("occurrences", sa.Column("scheduled_time", sa.Time(), nullable=True))
    # Written by the type's change, which no trigger sees: a command didn't change these rows
    op.execute("ALTER TABLE occurrences ALTER COLUMN scheduled_time TYPE time USING due_time")


def downgrade() -> None:
    op.drop_column("occurrences", "scheduled_time")
    op.drop_constraint(op.f("ck_series_times"), "series", type_="check")
    op.alter_column("series", "times", new_column_name="at", nullable=True)
    op.execute("ALTER TABLE series ALTER COLUMN at TYPE time USING at[1]")
