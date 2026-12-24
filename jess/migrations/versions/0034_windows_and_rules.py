"""
Your windows, opening hours and scheduling rules, in place of the item windows nothing wrote

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("windows", "opening_hours", "time_ranges", "rules", "rule_windows")
MODES = "('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')"
ZONE = "length(time_zone) BETWEEN 1 AND 64"
RANGE = "starts < ends OR ends = '00:00'"
SINGLE_KINDS = "('hours', 'gap', 'limit_week', 'longest_task', 'longest_without_break', 'break_per_hour')"
PARAMETERS = (
    "CASE kind"
    " WHEN 'hours' THEN minutes IS NULL AND tasks IS NULL AND break_minutes IS NULL AND starts IS NULL"
    " AND ends IS NULL"
    " WHEN 'gap' THEN minutes IS NOT NULL AND tasks IS NULL AND break_minutes IS NULL AND days IS NULL"
    " AND starts IS NULL AND ends IS NULL"
    " WHEN 'no_go' THEN starts IS NOT NULL AND ends IS NOT NULL AND minutes IS NULL AND tasks IS NULL"
    " AND break_minutes IS NULL"
    " WHEN 'limit_day' THEN break_minutes IS NULL AND days IS NULL AND num_nonnulls(minutes, tasks) = 1"
    " WHEN 'limit_week' THEN minutes IS NOT NULL AND tasks IS NULL AND break_minutes IS NULL AND days IS NULL"
    " AND starts IS NULL AND ends IS NULL"
    " WHEN 'longest_task' THEN minutes IS NOT NULL AND tasks IS NULL AND break_minutes IS NULL AND days IS NULL"
    " AND starts IS NULL AND ends IS NULL"
    " WHEN 'preferred' THEN starts IS NOT NULL AND ends IS NOT NULL AND minutes IS NULL AND tasks IS NULL"
    " AND break_minutes IS NULL"
    " WHEN 'longest_without_break' THEN minutes IS NOT NULL AND break_minutes IS NOT NULL AND tasks IS NULL"
    " AND days IS NULL AND starts IS NULL AND ends IS NULL"
    " WHEN 'break_per_hour' THEN break_minutes IS NOT NULL AND minutes IS NULL AND tasks IS NULL AND days IS NULL"
    " AND starts IS NULL AND ends IS NULL"
    " ELSE false END"
)
CHECKS = {
    "windows": {
        "name": "name = btrim(name) AND length(name) BETWEEN 1 AND 60",
        "zone_mode": "zone_mode IN ('follows_me', 'fixed')",
        "time_zone": f"(zone_mode = 'fixed') = (time_zone IS NOT NULL) AND {ZONE}",
    },
    "opening_hours": {"of": "num_nonnulls(place_id, mode) = 1", "mode": f"mode IN {MODES}", "time_zone": ZONE},
    "time_ranges": {
        "of": "num_nonnulls(window_id, opening_hours_id) = 1",
        "day": "num_nonnulls(weekday, on_date) = 1 AND weekday BETWEEN 0 AND 6",
        "closed": "(starts IS NULL) = (ends IS NULL) AND (starts IS NOT NULL OR on_date IS NOT NULL)",
        "range": RANGE,
    },
    "rules": {
        "strength": "strength IN ('always', 'ask_first', 'when_possible')",
        "applies_to": "num_nonnulls(space_id, item_id, mode) <= 1",
        "mode": f"mode IN {MODES}",
        "parameters": PARAMETERS,
        "minutes": "minutes BETWEEN 1 AND CASE kind WHEN 'limit_week' THEN 10080 ELSE 1440 END",
        "tasks": "tasks BETWEEN 1 AND 100",
        "break_minutes": "break_minutes BETWEEN 1 AND CASE kind WHEN 'break_per_hour' THEN 60 ELSE 1440 END",
        "days": "days <@ ARRAY[0,1,2,3,4,5,6]::smallint[] AND cardinality(days) BETWEEN 1 AND 7",
        "range": f"(starts IS NULL) = (ends IS NULL) AND ({RANGE})",
    },
}


def _fk(table: str, column: str, to: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{to}.id"], name=op.f(f"fk_{table}_{column}_{to}"))


def _create(table: str, *parts: sa.schema.SchemaItem) -> None:
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        *parts,
        *(sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in CHECKS.get(table, {}).items()),
        user_fk(table),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    )


def _create_hours() -> None:
    _create(
        "windows",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("zone_mode", sa.Text(), nullable=False),
        sa.Column("time_zone", sa.Text(), nullable=True),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        created_at_column(),
    )
    op.create_index("uq_windows_user_id_lower_name", "windows", ["user_id", sa.text("lower(name)")], unique=True)
    _create(
        "opening_hours",
        sa.Column("place_id", sa.Uuid(), nullable=True),
        sa.Column("mode", sa.Text(), nullable=True),
        sa.Column("time_zone", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        created_at_column(),
        _fk("opening_hours", "place_id", "places"),
        sa.UniqueConstraint("user_id", "place_id", name=op.f("uq_opening_hours_user_id_place_id")),
        sa.UniqueConstraint("user_id", "mode", name=op.f("uq_opening_hours_user_id_mode")),
    )
    _create(
        "time_ranges",
        sa.Column("window_id", sa.Uuid(), nullable=True),
        sa.Column("opening_hours_id", sa.Uuid(), nullable=True),
        sa.Column("weekday", sa.SmallInteger(), nullable=True),
        sa.Column("on_date", sa.Date(), nullable=True),
        sa.Column("starts", sa.Time(), nullable=True),
        sa.Column("ends", sa.Time(), nullable=True),
        _fk("time_ranges", "window_id", "windows"),
        _fk("time_ranges", "opening_hours_id", "opening_hours"),
    )
    for column in ("window_id", "opening_hours_id"):
        op.create_index(op.f(f"ix_time_ranges_{column}"), "time_ranges", [column])


def _create_rules() -> None:
    _create(
        "rules",
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("strength", sa.Text(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=True),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("mode", sa.Text(), nullable=True),
        sa.Column("minutes", sa.Integer(), nullable=True),
        sa.Column("tasks", sa.Integer(), nullable=True),
        sa.Column("break_minutes", sa.Integer(), nullable=True),
        sa.Column("days", ARRAY(sa.SmallInteger()), nullable=True),
        sa.Column("starts", sa.Time(), nullable=True),
        sa.Column("ends", sa.Time(), nullable=True),
        sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False),
        created_at_column(),
        _fk("rules", "space_id", "spaces"),
        item_fk("rules"),
    )
    for column in ("space_id", "item_id"):
        op.create_index(op.f(f"ix_rules_{column}"), "rules", [column])
    op.create_index(
        "uq_rules_single",
        "rules",
        ["user_id", "kind", "space_id", "item_id", "mode"],
        unique=True,
        postgresql_where=sa.text(f"kind IN {SINGLE_KINDS}"),
        postgresql_nulls_not_distinct=True,
    )
    _create(
        "rule_windows",
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("window_id", sa.Uuid(), nullable=False),
        _fk("rule_windows", "rule_id", "rules"),
        _fk("rule_windows", "window_id", "windows"),
        sa.UniqueConstraint("rule_id", "window_id", name=op.f("uq_rule_windows_rule_id_window_id")),
    )
    op.create_index(op.f("ix_rule_windows_window_id"), "rule_windows", ["window_id"])


def upgrade() -> None:
    op.drop_table("item_windows")
    _create_hours()
    _create_rules()
    run_sql_script("".join(protect_user_rows(table) + record_changes(table) for table in TABLES))


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    _create(
        "item_windows",
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("starts", sa.Time(), nullable=False),
        sa.Column("ends", sa.Time(), nullable=False),
        sa.CheckConstraint("starts < ends", name=op.f("ck_item_windows_range")),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name=op.f("ck_item_windows_weekday")),
        item_fk("item_windows"),
    )
    op.create_index(op.f("ix_item_windows_item_id"), "item_windows", ["item_id"])
    run_sql_script(protect_user_rows("item_windows") + record_changes("item_windows"))
