"""
The views you keep, and the address of the app a tool opens

Revision ID: 0134
Revises: 0133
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

revision: str = "0134"
down_revision: str | None = "0133"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "kept_views"
CHECKS = {
    "name": "name = btrim(name) AND length(name) BETWEEN 1 AND 60",
    "kind": "kind IN ('list', 'week')",
    "owner": "owner IN ('you', 'jess', 'together')",
    "status": "status IN ('not_started', 'planned', 'in_progress', 'waiting', 'done', 'paused', 'dropped')",
    "due": "due = 'this_month'",
    "planned": "planned IN ('today', 'no_time')",
    "asked": "length(asked) BETWEEN 1 AND 200",
}


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("asked", sa.Text(), nullable=True),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("label_id", sa.Uuid(), nullable=True),
        sa.Column("owner", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("window_id", sa.Uuid(), nullable=True),
        sa.Column("goal_id", sa.Uuid(), nullable=True),
        sa.Column("due", sa.Text(), nullable=True),
        sa.Column("planned", sa.Text(), nullable=True),
        created_at_column(),
        user_fk(TABLE),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{TABLE}_{name}")) for name, check in CHECKS.items()),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
    )
    op.create_index(f"uq_{TABLE}_user_id_lower_name", TABLE, ["user_id", sa.text("lower(name)")], unique=True)
    run_sql_script(protect_user_rows(TABLE) + record_changes(TABLE))
    op.add_column("tool_calls", sa.Column("opens", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("tool_calls", "opens")
    op.drop_table(TABLE)
