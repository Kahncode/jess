"""
What was looked up before a task's time

Revision ID: 0114
Revises: 0113
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0114"
down_revision: str | None = "0113"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "task_research"
_CHECKS = {
    "state": "state IN ('looking', 'nothing', 'done', 'failed', 'limited')",
    "ended": "(state = 'looking') = (ended_at IS NULL)",
    "asked": "state <> 'done' OR question IS NOT NULL",
}


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("for_day", sa.Date(), nullable=False),
        sa.Column("state", sa.Text(), server_default=sa.text("'looking'"), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("question", sa.Text(), nullable=True),
        created_at_column(),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{TABLE}_{name}")) for name, check in _CHECKS.items()),
        user_fk(TABLE),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f(f"fk_{TABLE}_item_id_items"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{TABLE}_run_id_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("run_id", name=op.f(f"uq_{TABLE}_run_id")),
    )
    op.create_index(f"ix_{TABLE}_item_id", TABLE, ["item_id"])
    op.create_index(f"uq_{TABLE}_looking", TABLE, ["item_id"], unique=True, postgresql_where="state = 'looking'")
    run_sql_script(protect_user_rows(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
