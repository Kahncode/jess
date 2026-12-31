"""
Jess's work on its own tasks, and what it prepares on the user's

Revision ID: 0111
Revises: 0110
Create Date: 2026-12-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0111"
down_revision: str | None = "0110"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "item_work"
_CHECKS = {
    "state": "state IN ('held', 'working', 'waiting', 'ended')",
    "ended": "(state = 'ended') = (ended_at IS NOT NULL)",
    "at_work": "state IN ('held', 'ended') OR run_id IS NOT NULL",
    "let_go": "NOT let_go OR state = 'ended'",
    "limited": "(limited_at IS NULL) = (limit_room IS NULL)",
    "in_a_row": "in_a_row >= 0",
}


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.false(), nullable=False)


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("occurrence_id", sa.Uuid(), nullable=True),
        _flag("off_schedule"),
        _flag("prepares"),
        sa.Column("state", sa.Text(), server_default=sa.text("'held'"), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("asked_by_run_id", sa.Uuid(), nullable=True),
        sa.Column("asked", sa.Text(), nullable=True),
        sa.Column("said", sa.Text(), nullable=True),
        sa.Column("doing", sa.Text(), nullable=True),
        sa.Column("in_a_row", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("looks_on", sa.Date(), nullable=True),
        sa.Column("limited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("limit_room", sa.Numeric(16, 8), nullable=True),
        sa.Column("finished_by", sa.Uuid(), nullable=True),
        sa.Column("corrected", sa.Text(), nullable=True),
        _flag("let_go"),
        created_at_column(),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{TABLE}_{name}")) for name, check in _CHECKS.items()),
        user_fk(TABLE),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f(f"fk_{TABLE}_item_id_items"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{TABLE}_run_id_runs")),
        sa.ForeignKeyConstraint(["asked_by_run_id"], ["runs.id"], name=op.f(f"fk_{TABLE}_asked_by_run_id_runs")),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
        sa.UniqueConstraint("run_id", name=op.f(f"uq_{TABLE}_run_id")),
    )
    op.create_index(f"ix_{TABLE}_item_id", TABLE, ["item_id"])
    op.create_index(f"uq_{TABLE}_going_on", TABLE, ["item_id"], unique=True, postgresql_where="state <> 'ended'")
    run_sql_script(protect_user_rows(TABLE))


def downgrade() -> None:
    op.drop_table(TABLE)
