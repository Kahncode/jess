"""
Conditions and reminders, each a wake; the follow-up preset

`conditions` and `reminders` are user data, written by commands; `condition_states` is the engine's own. Triggers keep
each wake: a condition's while it hasn't fired; a reminder's at its next moment, computed from the reminder, its item,
the item's oldest open occurrence and the home time zone, so a command or an undo that changes any of them moves it.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-23
"""

from collections.abc import Sequence
from pathlib import Path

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

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = "('not_started', 'planned', 'in_progress', 'waiting', 'done', 'paused', 'dropped')"
CONDITION_CHECKS = {
    "kind": "kind IN ('items.status', 'time.passed')",
    "what": (
        "CASE kind WHEN 'items.status' THEN item_id IS NOT NULL AND at IS NULL"
        " ELSE item_id IS NULL AND status IS NULL AND at IS NOT NULL END"
    ),
    "status": f"status IN {STATUSES}",
    "fired": "(fired_at IS NULL) = (fired_by IS NULL) AND (fired_at IS NULL) = (fired_for IS NULL)",
    "fired_by": "fired_by IN ('check', 'deadline') AND (fired_by <> 'deadline' OR deadline IS NOT NULL)",
}
REMINDER_CHECKS = {
    "kind": "kind IN ('at', 'before_due', 'condition')",
    "when": (
        "CASE kind"
        " WHEN 'at' THEN at IS NOT NULL AND days_before IS NULL AND time_of_day IS NULL AND condition_id IS NULL"
        " WHEN 'before_due' THEN at IS NULL AND days_before IS NOT NULL AND time_of_day IS NOT NULL"
        " AND condition_id IS NULL"
        " ELSE at IS NULL AND days_before IS NULL AND time_of_day IS NULL AND condition_id IS NOT NULL END"
    ),
    "days_before": "days_before BETWEEN 0 AND 365",
}
PRESETS = "('task', 'project', 'goal', 'objective')"
WAKES = Path(__file__).parents[1] / "sql" / "0016_reminders.sql"


def _create_conditions() -> None:
    op.create_table(
        "conditions",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fired_by", sa.Text(), nullable=True),
        sa.Column("fired_for", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_conditions_{name}")) for name, check in CONDITION_CHECKS.items()),
        item_fk("conditions"),
        user_fk("conditions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conditions")),
    )
    op.create_index(op.f("ix_conditions_item_id"), "conditions", ["item_id"])
    op.create_table(
        "condition_states",
        sa.Column("condition_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("state", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(state) <= 4096", name=op.f("ck_condition_states_state")),
        sa.ForeignKeyConstraint(
            ["condition_id"],
            ["conditions.id"],
            name=op.f("fk_condition_states_condition_id_conditions"),
            ondelete="CASCADE",
        ),
        user_fk("condition_states"),
        sa.PrimaryKeyConstraint("condition_id", name=op.f("pk_condition_states")),
    )


def _create_reminders() -> None:
    op.create_table(
        "reminders",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("days_before", sa.SmallInteger(), nullable=True),
        sa.Column("time_of_day", sa.Time(), nullable=True),
        sa.Column("condition_id", sa.Uuid(), nullable=True),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_for", sa.DateTime(timezone=True), nullable=True),
        sa.Column("occurrence_id", sa.Uuid(), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_reminders_{name}")) for name, check in REMINDER_CHECKS.items()),
        sa.ForeignKeyConstraint(["condition_id"], ["conditions.id"], name=op.f("fk_reminders_condition_id_conditions")),
        item_fk("reminders"),
        user_fk("reminders"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
    )
    op.create_index(op.f("ix_reminders_item_id"), "reminders", ["item_id"])
    op.create_index("uq_reminders_condition_id", "reminders", ["condition_id"], unique=True)


def _extend_wakes() -> None:
    for column, table in (("reminder_id", "reminders"), ("condition_id", "conditions")):
        op.add_column("wakes", sa.Column(column, sa.Uuid(), nullable=True))
        op.create_foreign_key(op.f(f"fk_wakes_{column}_{table}"), "wakes", table, [column], ["id"], ondelete="CASCADE")
        op.create_index(f"uq_wakes_{column}", "wakes", [column], unique=True)
    op.drop_constraint(op.f("ck_wakes_kind"), "wakes", type_="check")
    op.create_check_constraint(
        op.f("ck_wakes_kind"), "wakes", "kind IN ('routine', 'occurrence', 'reminder', 'condition')"
    )
    op.create_check_constraint(op.f("ck_wakes_reminder"), "wakes", "(kind = 'reminder') = (reminder_id IS NOT NULL)")
    op.create_check_constraint(op.f("ck_wakes_condition"), "wakes", "(kind = 'condition') = (condition_id IS NOT NULL)")


def _presets(presets: str) -> None:
    op.drop_constraint(op.f("ck_items_preset"), "items", type_="check")
    op.create_check_constraint(op.f("ck_items_preset"), "items", f"preset IN {presets}")


def upgrade() -> None:
    _create_conditions()
    _create_reminders()
    _extend_wakes()
    _presets(PRESETS.replace("'objective')", "'objective', 'follow_up')"))
    run_sql_script(
        protect_user_rows("conditions")
        + record_changes("conditions")
        + protect_user_rows("condition_states")
        + protect_user_rows("reminders")
        + record_changes("reminders")
        + WAKES.read_text(encoding="utf-8")
    )


def downgrade() -> None:
    run_sql_script("""
        DROP TRIGGER reminder_wake_settings ON settings;
        DROP TRIGGER reminder_wake_series ON series;
        DROP TRIGGER reminder_wake_occurrences ON occurrences;
        DROP TRIGGER reminder_wake_items ON items;
        DROP FUNCTION jess_reminder_wake_settings();
        DROP FUNCTION jess_reminder_wake_series();
        DROP FUNCTION jess_reminder_wake_occurrences();
        DROP FUNCTION jess_reminder_wake_items();
    """)
    op.execute("DELETE FROM wakes WHERE kind IN ('reminder', 'condition')")
    _presets(PRESETS)
    for check in ("condition", "reminder", "kind"):
        op.drop_constraint(op.f(f"ck_wakes_{check}"), "wakes", type_="check")
    op.create_check_constraint(op.f("ck_wakes_kind"), "wakes", "kind IN ('routine', 'occurrence')")
    for column, table in (("condition_id", "conditions"), ("reminder_id", "reminders")):
        op.drop_index(f"uq_wakes_{column}", table_name="wakes")
        op.drop_constraint(op.f(f"fk_wakes_{column}_{table}"), "wakes", type_="foreignkey")
        op.drop_column("wakes", column)
    op.drop_table("reminders")
    op.drop_table("condition_states")
    op.drop_table("conditions")
    run_sql_script("""
        DROP FUNCTION jess_sync_reminder_wakes(uuid);
        DROP FUNCTION jess_reminder_moment(uuid);
        DROP FUNCTION jess_reminder_wake_reminders();
        DROP FUNCTION jess_condition_wake();
    """)
