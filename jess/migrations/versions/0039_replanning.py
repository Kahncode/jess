"""
Replanning the week: its runs, pinned blocks, the exceptions you allowed, and what isn't planned before a day

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = f"""
    -- A run of the planner started or ended: an event of the live stream, as `jess_calendar_changed` writes one
    CREATE FUNCTION jess_plan_changed() RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        INSERT INTO events (user_id, tx, tables)
        VALUES (jess_user_id(), pg_current_xact_id()::text::bigint, ARRAY['plan_runs']);
        PERFORM pg_notify('jess_events', jess_user_id()::text);
    END $$;
    REVOKE ALL ON FUNCTION jess_plan_changed() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION jess_plan_changed() TO {APP_ROLE};
"""


def _create_runs() -> None:
    op.create_table(
        "plan_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("rule_id", sa.Uuid(), nullable=True),
        sa.Column("place_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("job_id", sa.BigInteger(), nullable=True),
        sa.Column("change_set_id", sa.Uuid(), nullable=True),
        sa.Column("result", JSONB(none_as_null=True), nullable=True),
        sa.Column("refusal", JSONB(none_as_null=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        sa.CheckConstraint("kind IN ('replan', 'exception')", name=op.f("ck_plan_runs_kind")),
        sa.CheckConstraint(
            "(kind = 'exception') = (item_id IS NOT NULL) AND (item_id IS NULL) = (rule_id IS NULL)"
            " AND (item_id IS NULL) = (place_at IS NULL)",
            name=op.f("ck_plan_runs_exception"),
        ),
        sa.CheckConstraint(
            "status IN ('running', 'planned', 'refused', 'interrupted')", name=op.f("ck_plan_runs_status")
        ),
        sa.CheckConstraint(
            "(status = 'planned') = (result IS NOT NULL) AND (status = 'refused') = (refusal IS NOT NULL)"
            " AND (status = 'running') = (finished_at IS NULL)",
            name=op.f("ck_plan_runs_ended"),
        ),
        sa.ForeignKeyConstraint(
            ["change_set_id"], ["change_sets.id"], name=op.f("fk_plan_runs_change_set_id_change_sets")
        ),
        user_fk("plan_runs"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_runs")),
    )
    op.create_index(
        "uq_plan_runs_running", "plan_runs", ["user_id"], unique=True, postgresql_where=sa.text("status = 'running'")
    )


def _create_choices() -> None:
    op.create_table(
        "plan_exceptions",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        created_at_column(),
        item_fk("plan_exceptions"),
        user_fk("plan_exceptions"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_exceptions")),
    )
    op.create_index(op.f("ix_plan_exceptions_item_id"), "plan_exceptions", ["item_id"])
    op.create_table(
        "avoided_times",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        created_at_column(),
        sa.CheckConstraint("starts_at < ends_at", name=op.f("ck_avoided_times_when")),
        item_fk("avoided_times"),
        user_fk("avoided_times"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_avoided_times")),
    )
    op.create_index(op.f("ix_avoided_times_item_id"), "avoided_times", ["item_id"])


def upgrade() -> None:
    _create_runs()
    _create_choices()
    op.add_column("blocks", sa.Column("pinned", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("items", sa.Column("plan_from", sa.Date(), nullable=True))
    op.add_column("items", sa.Column("due_at_risk", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("settings", sa.Column("planning_weeks", sa.Integer(), server_default=sa.text("1"), nullable=False))
    op.create_check_constraint(op.f("ck_settings_planning_weeks"), "settings", "planning_weeks BETWEEN 1 AND 4")
    choices = ("plan_exceptions", "avoided_times")
    script = protect_user_rows("plan_runs") + "".join(protect_user_rows(t) + record_changes(t) for t in choices)
    # The columns of items the app account may update are named one by one (0004)
    script += f"GRANT UPDATE (plan_from, due_at_risk) ON items TO {APP_ROLE};"
    run_sql_script(script + f"REVOKE DELETE ON plan_runs FROM {APP_ROLE};" + FUNCTION)


def downgrade() -> None:
    op.execute("DROP FUNCTION jess_plan_changed()")
    op.drop_column("settings", "planning_weeks")
    op.drop_column("items", "due_at_risk")
    op.drop_column("items", "plan_from")
    op.drop_column("blocks", "pinned")
    for table in ("avoided_times", "plan_exceptions", "plan_runs"):
        op.drop_table(table)
