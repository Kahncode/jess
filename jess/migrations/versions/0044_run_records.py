"""
Run records: model and agent runs beside scripts, their lease and fence token, what each did, called and read

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-25
"""

from collections.abc import Sequence
from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_TABLES = ("run_events", "tool_calls", "run_sources")
_FINISHED = (
    "(status = 'finished') = (result IS NOT NULL)"
    " AND (status IN ({})) = (output IS NOT NULL AND finished_at IS NOT NULL)"
)
_MISSED = " AND (status = 'missed') = (decision_id IS NOT NULL) AND (status <> 'missed' OR late_for IS NOT NULL)"
# Each check of `runs` that changes: as it is from now on, and as it was
CHECKS = {
    "kind": ("kind IN ('script', 'model', 'agent')", "kind IN ('script')"),
    "trigger": ("trigger IN ('wake', 'test_fire', 'chat', 'background', 'run')", "trigger IN ('wake', 'test_fire')"),
    "status": (
        "status IN ('running', 'finished', 'interrupted', 'skipped', 'blocked', 'missed', 'stopped')",
        "status IN ('running', 'finished', 'interrupted', 'skipped', 'blocked', 'missed')",
    ),
    "finished": (
        _FINISHED.format("'finished', 'skipped', 'blocked', 'missed', 'stopped'"),
        _FINISHED.format("'finished', 'skipped', 'blocked', 'missed'"),
    ),
    "missed": (
        "(kind <> 'script' OR (status = 'missed') = (job_id IS NULL))" + _MISSED,
        "(status = 'missed') = (job_id IS NULL)" + _MISSED,
    ),
}
NEW_CHECKS = {
    "of_routine": "(kind = 'script' OR trigger IN ('wake', 'test_fire')) = (routine IS NOT NULL)",
    "parent": "(trigger = 'run') = (parent_run_id IS NOT NULL)",
    "script": "kind <> 'script' OR (trigger IN ('wake', 'test_fire') AND grants = '{}' AND lease_expires_at IS NULL)",
    "cost": "cost >= 0",
    "fence_token": "fence_token >= 1",
}
COLUMNS = (
    "parent_run_id", "item_id", "change_set_id", "grants", "tainted", "cost", "lease_expires_at", "fence_token",
)  # fmt: skip

_FUNCTIONS = (Path(__file__).parents[1] / "sql" / "0003_functions.sql").read_text(encoding="utf-8")
_START = _FUNCTIONS.index("CREATE FUNCTION jess_record_change()")
_RECORD_CHANGE = _FUNCTIONS[_START : _FUNCTIONS.index("END $$;", _START) + len("END $$;")].replace(
    "CREATE FUNCTION", "CREATE OR REPLACE FUNCTION"
)
_MERGED = "original := old_row || prior.before;"
# A run's change set is written over several transactions: what someone else wrote in between is what its undo puts back
_MERGED_ACROSS = """original := old_row || coalesce((
            SELECT jsonb_object_agg(b.key, b.value) FROM jsonb_each(prior.before) b
            WHERE old_row -> b.key IS NOT DISTINCT FROM prior.after -> b.key
        ), '{}');"""

GRANTS = f"""
    -- The change set of a run's turn says more as the turn goes on, and open screens hear of each addition
    GRANT UPDATE (summary, space_id) ON change_sets TO {APP_ROLE};
    CREATE TRIGGER record_event_again AFTER UPDATE ON change_sets FOR EACH ROW EXECUTE FUNCTION jess_record_event();

    -- History
    REVOKE UPDATE, DELETE ON run_events, run_sources FROM {APP_ROLE};
    REVOKE DELETE ON tool_calls FROM {APP_ROLE};
"""


def upgrade() -> None:
    _add_columns()
    for name, (now, _) in CHECKS.items():
        op.drop_constraint(op.f(f"ck_runs_{name}"), "runs")
        op.create_check_constraint(op.f(f"ck_runs_{name}"), "runs", now)
    for name, check in NEW_CHECKS.items():
        op.create_check_constraint(op.f(f"ck_runs_{name}"), "runs", check)
    op.create_index("ix_runs_change_set_id", "runs", ["change_set_id"], postgresql_where="change_set_id IS NOT NULL")
    op.create_index("ix_runs_parent_run_id", "runs", ["parent_run_id"], postgresql_where="parent_run_id IS NOT NULL")
    op.add_column("plan_runs", sa.Column("asked_by_run_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f("fk_plan_runs_asked_by_run_id_runs"), "plan_runs", "runs", ["asked_by_run_id"], ["id"])
    _create_events()
    _create_tool_calls()
    _create_sources()
    run_sql_script("".join(protect_user_rows(table) for table in NEW_TABLES) + GRANTS)
    run_sql_script(_RECORD_CHANGE.replace(_MERGED, _MERGED_ACROSS))


def _add_columns() -> None:
    op.alter_column("runs", "routine", nullable=True)
    for column in (
        sa.Column("parent_run_id", sa.Uuid(), nullable=True),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("change_set_id", sa.Uuid(), nullable=True),
        sa.Column("grants", ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("tainted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("cost", sa.Numeric(12, 6), server_default="0", nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fence_token", sa.BigInteger(), server_default="1", nullable=False),
    ):
        op.add_column("runs", column)
    op.create_foreign_key(op.f("fk_runs_parent_run_id_runs"), "runs", "runs", ["parent_run_id"], ["id"])


def _run_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f(f"fk_{table}_run_id_runs"))


def _create_events() -> None:
    op.create_table(
        "run_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("data", JSONB(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("kind IN ('status', 'tool_call', 'tokens')", name=op.f("ck_run_events_kind")),
        _run_fk("run_events"),
        user_fk("run_events"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run_events")),
        sa.UniqueConstraint("run_id", "seq", name=op.f("uq_run_events_run_id_seq")),
    )


def _create_tool_calls() -> None:
    op.create_table(
        "tool_calls",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("arguments", JSONB(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("refusal", sa.Text(), nullable=True),
        created_at_column("started_at"),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('running', 'done', 'refused', 'failed')", name=op.f("ck_tool_calls_status")),
        sa.CheckConstraint(
            "(status = 'running') = (finished_at IS NULL) AND (status = 'done') = (result IS NOT NULL)"
            " AND (status IN ('refused', 'failed')) = (refusal IS NOT NULL)",
            name=op.f("ck_tool_calls_ended"),
        ),
        _run_fk("tool_calls"),
        user_fk("tool_calls"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_calls")),
    )
    op.create_index("ix_tool_calls_run_id", "tool_calls", ["run_id"])


def _create_sources() -> None:
    op.create_table(
        "run_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("calendar_id", sa.Text(), nullable=True),
        sa.Column("event_id", sa.Text(), nullable=True),
        sa.Column("untrusted", sa.Boolean(), nullable=False),
        created_at_column(),
        sa.CheckConstraint(
            "(kind = 'item') = (item_id IS NOT NULL) AND (kind = 'event') = (event_id IS NOT NULL)"
            " AND (kind = 'event') = (calendar_id IS NOT NULL) AND kind IN ('item', 'event')",
            name=op.f("ck_run_sources_kind"),
        ),
        _run_fk("run_sources"),
        user_fk("run_sources"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run_sources")),
        sa.UniqueConstraint(
            "run_id", "item_id", "calendar_id", "event_id",
            name=op.f("uq_run_sources_run_id_item_id_calendar_id_event_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )  # fmt: skip


def downgrade() -> None:
    run_sql_script(_RECORD_CHANGE)
    run_sql_script(f"""
        DROP TRIGGER record_event_again ON change_sets;
        REVOKE UPDATE (summary, space_id) ON change_sets FROM {APP_ROLE};
    """)
    for table in reversed(NEW_TABLES):
        op.drop_table(table)
    op.drop_constraint(op.f("fk_plan_runs_asked_by_run_id_runs"), "plan_runs")
    op.drop_column("plan_runs", "asked_by_run_id")
    # What the runs before knew nothing of
    op.execute("UPDATE wakes SET run_id = NULL WHERE run_id IN (SELECT id FROM runs WHERE kind <> 'script')")
    op.execute("DELETE FROM runs WHERE kind <> 'script'")
    op.execute("UPDATE runs SET status = 'interrupted', output = NULL, finished_at = NULL WHERE status = 'stopped'")
    for name in NEW_CHECKS:
        op.drop_constraint(op.f(f"ck_runs_{name}"), "runs")
    op.drop_index("ix_runs_parent_run_id", "runs")
    op.drop_index("ix_runs_change_set_id", "runs")
    op.drop_constraint(op.f("fk_runs_parent_run_id_runs"), "runs")
    for column in COLUMNS:
        op.drop_column("runs", column)
    for name, (_, before) in CHECKS.items():
        op.drop_constraint(op.f(f"ck_runs_{name}"), "runs")
        op.create_check_constraint(op.f(f"ck_runs_{name}"), "runs", before)
    op.alter_column("runs", "routine", nullable=False)
