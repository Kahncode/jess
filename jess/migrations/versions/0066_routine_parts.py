"""
Routines: their parts and what each run showed, the runs of parts of your own, and which windows are for work

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import (
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAME = "name = btrim(name) AND length(name) BETWEEN 1 AND 100"
_NEW_PAGES = "('each_time', 'each_week')"
_CHECKS = {
    "made_routines": {
        "name": _NAME,
        "follows": "follows IN ('first_window', 'work_end', 'work_week_end')",
        "time": "(follows IS NULL) = (at IS NOT NULL) AND (at IS NULL) = (days IS NULL)"
        " AND (at IS NOT NULL OR NOT monthly)",
        "days": "cardinality(days) BETWEEN 1 AND 7 AND days <@ ARRAY[0, 1, 2, 3, 4, 5, 6]::smallint[]",
    },
    "routine_parts": {
        "name": _NAME,
        "own": "(kind IS NULL) = (words IS NOT NULL) AND (kind IS NULL) = (name IS NOT NULL)"
        " AND (kind IS NULL) = (settings IS NULL)",
        "words": "length(words) BETWEEN 1 AND 4000",
        "page": "(page_id IS NULL OR kind IS NULL) AND (new_page IS NULL OR page_id IS NOT NULL)"
        f" AND new_page IN {_NEW_PAGES}",
    },
    "routine_runs": {},
    "routine_run_parts": {
        "state": "state IN ('shown', 'nothing', 'failed', 'yours')",
        "new_page": f"new_page IN {_NEW_PAGES}",
    },
}
_TRIGGERS = "'wake', 'test_fire', 'chat', 'background', 'run', 'answer'"


def _create(table: str, key: str, *columns: sa.Column | sa.Constraint) -> None:
    checks = [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in _CHECKS[table].items()]
    op.create_table(
        table,
        sa.Column(key, sa.Uuid(), nullable=False),
        user_id_column(),
        *columns,
        created_at_column(),
        *checks,
        user_fk(table),
        sa.PrimaryKeyConstraint(key, name=op.f(f"pk_{table}")),
    )


def _key(table: str, column: str, to: str, on_delete: str | None = None) -> sa.ForeignKeyConstraint:
    name = op.f(f"fk_{table}_{column}_{to.partition('.')[0]}")
    return sa.ForeignKeyConstraint([column], [to], name=name, ondelete=on_delete)


def _create_routines() -> None:
    _create(
        "made_routines",
        "id",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("answered", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("follows", sa.Text(), nullable=True),
        sa.Column("at", sa.Time(), nullable=True),
        sa.Column("days", postgresql.ARRAY(sa.SmallInteger()), nullable=True),
        sa.Column("monthly", sa.Boolean(), server_default="false", nullable=False),
    )
    _create(
        "routine_parts",
        "id",
        sa.Column("routine_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_on", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("kind", sa.Text(), nullable=True),
        sa.Column("settings", postgresql.JSONB(), nullable=True),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("words", sa.Text(), nullable=True),
        sa.Column("page_id", sa.Uuid(), nullable=True),
        sa.Column("new_page", sa.Text(), nullable=True),
        _key("routine_parts", "routine_id", "made_routines.id"),
    )
    op.create_index("ix_routine_parts_routine_id", "routine_parts", ["routine_id"])


def _create_runs() -> None:
    _create(
        "routine_runs",
        "run_id",
        sa.Column("routine_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("lines", postgresql.ARRAY(sa.Text()), nullable=True),
        sa.Column("wording_run_id", sa.Uuid(), nullable=True),
        _key("routine_runs", "run_id", "runs.id"),
        _key("routine_runs", "wording_run_id", "runs.id"),
    )
    for column in ("routine_id", "wording_run_id"):
        op.create_index(f"ix_routine_runs_{column}", "routine_runs", [column])
    table = "routine_run_parts"
    _create(
        table,
        "id",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("part_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("rows", postgresql.JSONB(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("words", sa.Text(), nullable=True),
        sa.Column("template_id", sa.Uuid(), nullable=True),
        sa.Column("new_page", sa.Text(), nullable=True),
        sa.Column("page_id", sa.Uuid(), nullable=True),
        sa.Column("page_week", sa.Date(), nullable=True),
        sa.Column("part_run_id", sa.Uuid(), nullable=True),
        sa.Column("chat_id", sa.Uuid(), nullable=True),
        _key(table, "run_id", "routine_runs.run_id"),
        _key(table, "part_run_id", "runs.id"),
        _key(table, "chat_id", "chats.id", "SET NULL"),
        sa.UniqueConstraint("run_id", "position", name=op.f(f"uq_{table}_run_id_position")),
    )
    for column in ("part_id", "part_run_id", "chat_id"):
        op.create_index(f"ix_{table}_{column}", table, [column])


def _triggers(more: str) -> None:
    """What may start a run."""
    op.drop_constraint(op.f("ck_runs_trigger"), "runs", type_="check")
    op.create_check_constraint(op.f("ck_runs_trigger"), "runs", f"trigger IN ({_TRIGGERS}{more})")


def upgrade() -> None:
    op.add_column("windows", sa.Column("work", sa.Boolean(), server_default="false", nullable=False))
    _triggers(", 'routine_part'")
    _create_routines()
    _create_runs()
    recorded = "".join(protect_user_rows(each) + record_changes(each) for each in ("made_routines", "routine_parts"))
    run_sql_script(recorded + protect_user_rows("routine_runs") + protect_user_rows("routine_run_parts"))


def downgrade() -> None:
    for table in ("routine_run_parts", "routine_runs", "routine_parts", "made_routines"):
        op.drop_table(table)
    # The runs of parts mean nothing to the release before, which has no such trigger
    op.execute("UPDATE runs SET trigger = 'background' WHERE trigger = 'routine_part'")
    _triggers("")
    op.drop_column("windows", "work")
