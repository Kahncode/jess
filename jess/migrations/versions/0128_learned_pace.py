"""
What happened to each task and each day, and what is learned from it: how long things take, and how much gets done

Revision ID: 0128
Revises: 0127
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

revision: str = "0128"
down_revision: str | None = "0127"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANGES, FINISHED, DAYS = "block_changes", "finished_tasks", "day_times"
RATIOS, CAPACITIES = "learned_ratios", "learned_capacities"
MODE = "mode IN ('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')"
CHANGE_CHECKS = {
    "kind": "kind IN ('moved', 'longer', 'shorter', 'split')",
    "minutes": "minutes_before >= 0 AND minutes_after >= 0",
}
FINISHED_CHECKS = {
    "mode": MODE,
    "took": "took IN ('quicker', 'about_right', 'longer')",
    "minutes": "said_min >= 1 AND planned_min >= 0 AND spent_min BETWEEN 0 AND planned_min",
}
DAY_CHECKS = {
    "mode": MODE,
    "what": "what IN ('done', 'slipped', 'event', 'meetings')",
    "item": "(what = 'meetings') = (item_id IS NULL)",
    "minutes": "minutes >= 0 AND said_min >= 0",
    "when": "(starts_at IS NULL) = (ends_at IS NULL) AND starts_at < ends_at",
}
RATIO_CHECKS = {
    "mode": MODE,
    "of": (
        "(of = 'everything' AND mode IS NULL AND project_id IS NULL)"
        " OR (of = 'mode' AND mode IS NOT NULL AND project_id IS NULL) OR (of = 'project' AND project_id IS NOT NULL)"
    ),
    "ratio": "ratio > 0 AND ratio < 'Infinity' AND spread >= 0 AND spread < 'Infinity' AND tasks >= 0",
}
CAPACITY_CHECKS = {
    "mode": MODE,
    "of": "num_nonnulls(weekday, mode, window_id) = CASE of WHEN 'day' THEN 0 ELSE 1 END",
    "which": (
        "of = 'day' OR (of = 'weekday' AND weekday BETWEEN 0 AND 6) OR (of = 'mode' AND mode IS NOT NULL)"
        " OR (of = 'window' AND window_id IS NOT NULL)"
    ),
    "minutes": "minutes >= 0 AND days >= 0",
}


def _column(name: str, type_: sa.types.TypeEngine, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, type_, nullable=nullable)


def _table(name: str, checks: dict[str, str], *columns: sa.Column, of_items: bool = True) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *columns,
        *(sa.CheckConstraint(check, name=op.f(f"ck_{name}_{key}")) for key, check in checks.items()),
        user_fk(name),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
    )
    if of_items:
        op.create_foreign_key(op.f(f"fk_{name}_item_id_items"), name, "items", ["item_id"], ["id"], ondelete="CASCADE")
        op.create_index(op.f(f"ix_{name}_item_id"), name, ["item_id"])
    run_sql_script(protect_user_rows(name))


def upgrade() -> None:
    uuid, number, words, moment = sa.Uuid(), sa.Integer(), sa.Text(), sa.DateTime(timezone=True)
    _table(
        CHANGES,
        CHANGE_CHECKS,
        _column("item_id", uuid),
        _column("block_id", uuid),
        _column("kind", words),
        _column("minutes_before", number),
        _column("minutes_after", number),
        _column("at", moment),
    )
    # Undoing the change of the block takes it along
    run_sql_script(record_changes(CHANGES))
    _table(
        FINISHED,
        FINISHED_CHECKS,
        _column("item_id", uuid),
        _column("done_at", moment),
        _column("day", sa.Date()),
        _column("mode", words, nullable=True),
        _column("project_id", uuid, nullable=True),
        _column("said_min", number, nullable=True),
        _column("planned_min", number),
        _column("spent_min", number),
        _column("took", words, nullable=True),
        *(_column(name, number) for name in ("moved", "resized", "split", "slipped", "event_there")),
        created_at_column(),
    )
    op.create_index(op.f(f"ix_{FINISHED}_done_at"), FINISHED, ["done_at"])
    _table(
        DAYS,
        DAY_CHECKS,
        _column("day", sa.Date()),
        _column("what", words),
        _column("item_id", uuid, nullable=True),
        _column("mode", words, nullable=True),
        _column("project_id", uuid, nullable=True),
        _column("starts_at", moment, nullable=True),
        _column("ends_at", moment, nullable=True),
        _column("minutes", number),
        _column("said_min", number, nullable=True),
        created_at_column(),
    )
    op.create_index(op.f(f"ix_{DAYS}_day"), DAYS, ["day"])
    _table(
        RATIOS,
        RATIO_CHECKS,
        _column("of", words),
        _column("mode", words, nullable=True),
        _column("project_id", uuid, nullable=True),
        _column("ratio", sa.Double()),
        _column("spread", sa.Double()),
        _column("tasks", number),
        created_at_column(),
        of_items=False,
    )
    _table(
        CAPACITIES,
        CAPACITY_CHECKS,
        _column("of", words),
        _column("weekday", sa.SmallInteger(), nullable=True),
        _column("mode", words, nullable=True),
        _column("window_id", uuid, nullable=True),
        _column("minutes", number),
        _column("days", number),
        created_at_column(),
        of_items=False,
    )


def downgrade() -> None:
    for table in (CAPACITIES, RATIOS, DAYS, FINISHED, CHANGES):
        op.drop_table(table)
