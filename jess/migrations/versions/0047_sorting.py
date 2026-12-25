"""
Sorting what you add: the things found in each capture, and the run and the change set that sorted it

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OUTCOMES = "'added', 'matched', 'asked', 'proposed', 'skipped', 'nothing', 'unsorted'"
STATES = "'waiting', 'failed', 'to_read', 'to_sort'"
# As they are from now on, and as they were
CHECKS = {
    "state": (f"state IN ({STATES}, 'sorted')", f"state IN ({STATES})"),
    "why": (
        (
            "(state <> 'failed' OR failure IS NOT NULL) AND (failure IS NULL OR state IN ('failed', 'to_sort'))"
            " AND (failure IS NULL) = (why IS NULL)"
        ),
        "(state = 'failed') = (failure IS NOT NULL) AND (failure IS NULL) = (why IS NULL)",
    ),
}


def _checks(which: int) -> None:
    for name, rules in CHECKS.items():
        op.drop_constraint(op.f(f"ck_captures_{name}"), "captures", type_="check")
        op.create_check_constraint(op.f(f"ck_captures_{name}"), "captures", rules[which])


def _things() -> None:
    table = "capture_things"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("capture_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("reading", JSONB(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        created_at_column(),
        sa.CheckConstraint(f"outcome IN ({OUTCOMES})", name=op.f(f"ck_{table}_outcome")),
        sa.CheckConstraint(
            "(outcome IN ('proposed', 'skipped', 'nothing')) = (item_id IS NULL)", name=op.f(f"ck_{table}_item")
        ),
        sa.ForeignKeyConstraint(
            ["capture_id"], ["captures.id"], name=op.f(f"fk_{table}_capture_id_captures"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["item_id"], ["items.id"], name=op.f(f"fk_{table}_item_id_items")),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("capture_id", "position", name=op.f(f"uq_{table}_capture_id_position")),
    )
    op.create_index(op.f(f"ix_{table}_item_id"), table, ["item_id"])
    run_sql_script(protect_user_rows(table) + record_changes(table))


def upgrade() -> None:
    op.add_column("captures", sa.Column("run_id", sa.Uuid(), nullable=True))
    op.add_column("captures", sa.Column("change_set_id", sa.Uuid(), nullable=True))
    _checks(0)
    _things()


def downgrade() -> None:
    op.drop_table("capture_things")
    # What was sorted is in the items it became: nothing waits to be sorted again
    op.execute("DELETE FROM captures WHERE state = 'sorted'")
    op.execute("UPDATE captures SET failure = NULL, why = NULL, next_try_at = NULL WHERE state = 'to_sort'")
    _checks(1)
    op.drop_column("captures", "change_set_id")
    op.drop_column("captures", "run_id")
