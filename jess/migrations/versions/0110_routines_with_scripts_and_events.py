"""
Routines: parts that are a script or a skill, what starts one on an event, and what a part gave those after it

Revision ID: 0110
Revises: 0109
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0110"
down_revision: str | None = "0109"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROUTINES, PARTS, SHOWN, WATCHES, EVENTS = (
    "made_routines",
    "routine_parts",
    "routine_run_parts",
    "routine_watches",
    "routine_events",
)
_PAGE = "(new_page IS NULL OR page_id IS NOT NULL) AND new_page IN ('each_time', 'each_week')"
_BEFORE = {
    (ROUTINES, "time"): "(follows IS NULL) = (at IS NOT NULL) AND (at IS NULL) = (days IS NULL)"
    " AND (at IS NOT NULL OR NOT monthly)",
    (PARTS, "own"): "(kind IS NULL) = (words IS NOT NULL) AND (kind IS NULL) = (name IS NOT NULL)"
    " AND (kind IS NULL) = (settings IS NULL)",
    (PARTS, "page"): f"(page_id IS NULL OR kind IS NULL) AND {_PAGE}",
    (SHOWN, "state"): "state IN ('shown', 'nothing', 'failed', 'yours')",
}
_AFTER = {
    (ROUTINES, "time"): "num_nonnulls(follows, at, event) = 1 AND (at IS NULL) = (days IS NULL)"
    " AND (at IS NOT NULL OR NOT monthly)",
    (PARTS, "own"): "num_nonnulls(kind, words, script, skill) = 1 AND (kind IS NULL OR name IS NULL)"
    " AND (words IS NULL OR name IS NOT NULL) AND (words IS NULL) = (settings IS NOT NULL)",
    (PARTS, "page"): f"(page_id IS NULL OR words IS NOT NULL) AND {_PAGE}",
    (SHOWN, "state"): "state IN ('shown', 'nothing', 'failed', 'yours', 'next')",
}
_EVENT = (
    "event IN ('new_mail', 'file_added', 'meeting_ended', 'condition')"
    " AND (event IS NOT NULL OR num_nonnulls(event_who, event_project_id) = 0)"
    " AND (event = 'condition') = (event_condition IS NOT NULL)"
)


def _columns(kind: type[sa.types.TypeEngine], *names: str) -> list[sa.Column]:
    return [sa.Column(name, kind(), nullable=True) for name in names]


_ADDED = {
    ROUTINES: lambda: [
        *_columns(sa.Text, "event", "event_who"),
        *_columns(sa.Uuid, "event_project_id"),
        *_columns(postgresql.JSONB, "event_condition"),
        sa.Column("asked", sa.Boolean(), server_default="false", nullable=False),
    ],
    PARTS: lambda: _columns(sa.Text, "script", "skill"),
    SHOWN: lambda: [*_columns(sa.Text, "script", "skill"), *_columns(postgresql.JSONB, "settings", "gave")],
}


def _check_as(rules: dict[tuple[str, str], str]) -> None:
    for (table, name), rule in rules.items():
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _of_routine(table: str) -> sa.ForeignKeyConstraint:
    name = op.f(f"fk_{table}_routine_id_{ROUTINES}")
    return sa.ForeignKeyConstraint(["routine_id"], [f"{ROUTINES}.id"], name=name, ondelete="CASCADE")


def _create_watches() -> None:
    op.create_table(
        WATCHES,
        sa.Column("routine_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("watches", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=True),
        _of_routine(WATCHES),
        user_fk(WATCHES),
        sa.PrimaryKeyConstraint("routine_id", name=op.f(f"pk_{WATCHES}")),
    )
    op.create_table(
        EVENTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("routine_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("row", postgresql.JSONB(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        created_at_column(),
        _of_routine(EVENTS),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{EVENTS}_run_id_runs")),
        user_fk(EVENTS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{EVENTS}")),
        sa.UniqueConstraint("routine_id", "key", name=op.f(f"uq_{EVENTS}_routine_id_key")),
    )
    op.create_index(f"ix_{EVENTS}_run_id", EVENTS, ["run_id"])


def upgrade() -> None:
    for table, columns in _ADDED.items():
        for column in columns():
            op.add_column(table, column)
    _check_as(_AFTER)
    op.create_check_constraint(op.f(f"ck_{ROUTINES}_event"), ROUTINES, _EVENT)
    op.create_index(op.f(f"ix_{PARTS}_skill"), PARTS, ["skill"])
    _create_watches()
    run_sql_script(protect_user_rows(WATCHES) + protect_user_rows(EVENTS))


def downgrade() -> None:
    op.drop_table(EVENTS)
    op.drop_table(WATCHES)
    # What the release before can't hold goes: it has no such parts, and nothing that starts on an event
    of_event = f"SELECT id FROM {ROUTINES} WHERE event IS NOT NULL"
    for table in (PARTS, ROUTINES):
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER record_change")
    op.execute(f"DELETE FROM {PARTS} WHERE script IS NOT NULL OR skill IS NOT NULL OR routine_id IN ({of_event})")
    op.execute(f"DELETE FROM {ROUTINES} WHERE event IS NOT NULL")
    for table in (PARTS, ROUTINES):
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER record_change")
    op.execute(f"UPDATE {SHOWN} SET state = 'failed', problem = 'stopped' WHERE state = 'next'")
    op.drop_index(op.f(f"ix_{PARTS}_skill"), PARTS)
    op.drop_constraint(op.f(f"ck_{ROUTINES}_event"), ROUTINES, type_="check")
    _check_as(_BEFORE)
    for table, columns in _ADDED.items():
        for column in columns():
            op.drop_column(table, column.name)
