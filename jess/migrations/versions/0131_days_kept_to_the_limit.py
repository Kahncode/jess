"""
Days you keep to your limit, whatever is urgent, and the replan that was asked for it

Revision ID: 0131
Revises: 0130
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0131"
down_revision: str | None = "0130"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE, CHECK = "kept_days", sa.schema.conv("ck_plan_runs_keep_day")


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("day", sa.Date(), nullable=False),
        created_at_column(),
        user_fk(TABLE),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
    )
    op.create_index("uq_kept_days_user_id_day", TABLE, ["user_id", "day"], unique=True)
    run_sql_script(protect_user_rows(TABLE) + record_changes(TABLE))
    op.add_column("plan_runs", sa.Column("keep_day", sa.Date(), nullable=True))
    op.create_check_constraint(CHECK, "plan_runs", "keep_day IS NULL OR kind = 'replan'")


def downgrade() -> None:
    op.drop_constraint(CHECK, "plan_runs")
    op.drop_column("plan_runs", "keep_day")
    op.drop_table(TABLE)
