"""
The items chosen for a week, one row per item and week

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "week_objectives",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("week", sa.Date(), nullable=False),
        sa.Column("dismissed", sa.Boolean(), server_default=sa.false(), nullable=False),
        created_at_column(),
        sa.CheckConstraint(
            "week > '2001-01-01' AND EXTRACT(isodow FROM week) IN (1, 5, 6, 7)", name=op.f("ck_week_objectives_week")
        ),
        item_fk("week_objectives"),
        user_fk("week_objectives"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_week_objectives")),
    )
    # The same week whichever day it starts on, Friday to Monday: 01/01/2001 is a Monday
    op.create_index(
        "uq_week_objectives_item_id_week",
        "week_objectives",
        ["item_id", sa.text("((week - '2001-01-01'::date + 3) / 7)")],
        unique=True,
    )
    run_sql_script(protect_user_rows("week_objectives") + record_changes("week_objectives"))


def downgrade() -> None:
    op.drop_table("week_objectives")
