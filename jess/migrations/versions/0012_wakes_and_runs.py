"""
The time engine: runs, the routines turned on, and the wakes the worker claims

`routines` is written by commands. `wakes` is the engine's own schedule, and `runs` history: neither is recorded by the
command layer, and the app account never deletes a run. Writing a wake that is due wakes the worker's loop at once
(`NOTIFY jess_wakes`).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = r"~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$' AND length({0}) <= 100"
RUN_CHECKS = {
    "kind": "kind IN ('script')",
    "trigger": "trigger IN ('wake', 'test_fire')",
    "status": "status IN ('running', 'finished', 'interrupted')",
    "result": "result IN ('deliver', 'silent', 'progress', 'failed', 'needs_you')",
    "routine": "routine " + NAME.format("routine"),
    "output": "length(output) <= 100000",
    "finished": ("(status = 'finished') = (result IS NOT NULL AND output IS NOT NULL AND finished_at IS NOT NULL)"),
    "wake": "(trigger = 'wake') = (wake_id IS NOT NULL)",
}
FUNCTIONS = f"""
    -- A wake written due (new, moved, or let go by its run) wakes the worker's loop, which reads the next one again
    CREATE FUNCTION jess_wake_written() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    BEGIN
        PERFORM pg_notify('jess_wakes', '');
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_wake_written() FROM PUBLIC;
    CREATE TRIGGER wake_written AFTER INSERT OR UPDATE OF due_at, run_id ON wakes
        FOR EACH ROW WHEN (NEW.run_id IS NULL) EXECUTE FUNCTION jess_wake_written();

    REVOKE DELETE ON runs FROM {APP_ROLE};
"""


def _create_runs() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("trigger", sa.Text(), nullable=False),
        sa.Column("routine", sa.Text(), nullable=False),
        sa.Column("wake_id", sa.Uuid(), nullable=True),
        sa.Column("job_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("output", sa.Text(), nullable=True),
        created_at_column("started_at"),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        *(sa.CheckConstraint(check, name=op.f(f"ck_runs_{name}")) for name, check in RUN_CHECKS.items()),
        user_fk("runs"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_runs")),
    )
    op.create_index("ix_runs_user_id_routine_started_at", "runs", ["user_id", "routine", "started_at"])
    op.create_index("ix_runs_status", "runs", ["status"], postgresql_where=sa.text("status = 'running'"))


def _create_routines_and_wakes() -> None:
    op.create_table(
        "routines",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("tested_run_id", sa.Uuid(), nullable=False),
        created_at_column(),
        sa.CheckConstraint("name " + NAME.format("name"), name=op.f("ck_routines_name")),
        sa.ForeignKeyConstraint(["tested_run_id"], ["runs.id"], name=op.f("fk_routines_tested_run_id_runs")),
        user_fk("routines"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_routines")),
        sa.UniqueConstraint("user_id", "name", name=op.f("uq_routines_user_id_name")),
    )
    op.create_table(
        "wakes",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("routine_id", sa.Uuid(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        created_at_column(),
        sa.CheckConstraint("kind IN ('routine')", name=op.f("ck_wakes_kind")),
        sa.CheckConstraint("(kind = 'routine') = (routine_id IS NOT NULL)", name=op.f("ck_wakes_routine")),
        sa.ForeignKeyConstraint(
            ["routine_id"], ["routines.id"], name=op.f("fk_wakes_routine_id_routines"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name=op.f("fk_wakes_run_id_runs")),
        user_fk("wakes"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wakes")),
    )
    op.create_index("uq_wakes_routine_id", "wakes", ["routine_id"], unique=True)
    op.create_index("ix_wakes_due_at", "wakes", ["due_at"], postgresql_where=sa.text("run_id IS NULL"))


def upgrade() -> None:
    _create_runs()
    _create_routines_and_wakes()
    run_sql_script(
        protect_user_rows("runs")
        + protect_user_rows("routines")
        + record_changes("routines")
        + protect_user_rows("wakes")
        + FUNCTIONS
    )


def downgrade() -> None:
    op.drop_table("wakes")
    op.drop_table("routines")
    op.drop_table("runs")
    run_sql_script("DROP FUNCTION jess_wake_written();")
