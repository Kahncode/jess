"""
Repeating series and their occurrences, each open occurrence a wake

`series` and `occurrences` are user data, written by commands. A trigger keeps each open occurrence's wake at its due
time, so a command or an undo that moves, skips or brings one back moves its wake too.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-23
"""

from collections.abc import Sequence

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

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SERIES_CHECKS = {
    "kind": "kind IN ('schedule', 'after_done')",
    "repeat": (
        "CASE kind WHEN 'schedule' THEN rule IS NOT NULL AND if_missed IS NOT NULL AND every IS NULL AND unit IS NULL"
        " ELSE rule IS NULL AND if_missed IS NULL AND every IS NOT NULL AND unit IS NOT NULL END"
    ),
    "rule": "length(rule) BETWEEN 1 AND 500",
    "every": "every BETWEEN 1 AND 1000",
    "unit": "unit IN ('days', 'weeks', 'months', 'years')",
    "zone_mode": "zone_mode IN ('follows_me', 'fixed')",
    "time_zone": "(zone_mode = 'fixed') = (time_zone IS NOT NULL) AND length(time_zone) BETWEEN 1 AND 64",
    "if_missed": "if_missed IN ('still_needed', 'skip')",
}
OCCURRENCE_CHECKS = {
    "status": "status IN ('open', 'done', 'missed', 'skipped')",
    "exception": "exception IN ('moved', 'changed')",
    "done_at": "(status = 'done') = (done_at IS NOT NULL)",
    "window": "earliest <= ideal AND ideal <= latest AND earliest <= latest",
}

FUNCTIONS = """
    -- An open occurrence is a wake at its due time; once done, missed or skipped, it has none
    CREATE FUNCTION jess_occurrence_wake() RETURNS trigger
    LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
    BEGIN
        IF NEW.status = 'open' THEN
            INSERT INTO wakes (id, user_id, kind, occurrence_id, due_at)
            VALUES (uuidv7(), NEW.user_id, 'occurrence', NEW.id, NEW.due_at)
            ON CONFLICT (occurrence_id) DO UPDATE SET due_at = excluded.due_at;
        ELSE
            DELETE FROM wakes WHERE occurrence_id = NEW.id;
        END IF;
        RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION jess_occurrence_wake() FROM PUBLIC;
    CREATE TRIGGER occurrence_wake_inserted AFTER INSERT ON occurrences
        FOR EACH ROW EXECUTE FUNCTION jess_occurrence_wake();
    CREATE TRIGGER occurrence_wake_updated AFTER UPDATE OF status, due_at ON occurrences
        FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status OR OLD.due_at IS DISTINCT FROM NEW.due_at)
        EXECUTE FUNCTION jess_occurrence_wake();
"""


def _create_series() -> None:
    op.create_table(
        "series",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("rule", sa.Text(), nullable=True),
        sa.Column("every", sa.Integer(), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("at", sa.Time(), nullable=True),
        sa.Column("zone_mode", sa.Text(), nullable=False),
        sa.Column("time_zone", sa.Text(), nullable=True),
        sa.Column("if_missed", sa.Text(), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_series_{name}")) for name, check in SERIES_CHECKS.items()),
        item_fk("series"),
        user_fk("series"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_series")),
    )
    op.create_index("uq_series_item_id", "series", ["item_id"], unique=True, postgresql_where="stopped_at IS NULL")


def _create_occurrences() -> None:
    op.create_table(
        "occurrences",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("series_id", sa.Uuid(), nullable=False),
        sa.Column("scheduled_on", sa.Date(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("due_time", sa.Time(), nullable=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("earliest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ideal", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), server_default="open", nullable=False),
        sa.Column("exception", sa.Text(), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        *(sa.CheckConstraint(check, name=op.f(f"ck_occurrences_{name}")) for name, check in OCCURRENCE_CHECKS.items()),
        sa.ForeignKeyConstraint(["series_id"], ["series.id"], name=op.f("fk_occurrences_series_id_series")),
        user_fk("occurrences"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_occurrences")),
    )
    op.create_index("ix_occurrences_series_id_due_at", "occurrences", ["series_id", "due_at"])


def _extend_wakes() -> None:
    op.add_column("wakes", sa.Column("occurrence_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_wakes_occurrence_id_occurrences"),
        "wakes",
        "occurrences",
        ["occurrence_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("uq_wakes_occurrence_id", "wakes", ["occurrence_id"], unique=True)
    op.drop_constraint(op.f("ck_wakes_kind"), "wakes", type_="check")
    op.create_check_constraint(op.f("ck_wakes_kind"), "wakes", "kind IN ('routine', 'occurrence')")
    op.create_check_constraint(
        op.f("ck_wakes_occurrence"), "wakes", "(kind = 'occurrence') = (occurrence_id IS NOT NULL)"
    )


def upgrade() -> None:
    _create_series()
    _create_occurrences()
    _extend_wakes()
    run_sql_script(
        protect_user_rows("series")
        + record_changes("series")
        + protect_user_rows("occurrences")
        + record_changes("occurrences")
        + FUNCTIONS
    )


def downgrade() -> None:
    op.execute("DELETE FROM wakes WHERE kind = 'occurrence'")
    op.drop_constraint(op.f("ck_wakes_occurrence"), "wakes", type_="check")
    op.drop_constraint(op.f("ck_wakes_kind"), "wakes", type_="check")
    op.create_check_constraint(op.f("ck_wakes_kind"), "wakes", "kind IN ('routine')")
    op.drop_index("uq_wakes_occurrence_id", table_name="wakes")
    op.drop_constraint(op.f("fk_wakes_occurrence_id_occurrences"), "wakes", type_="foreignkey")
    op.drop_column("wakes", "occurrence_id")
    op.drop_table("occurrences")
    op.drop_table("series")
    run_sql_script("DROP FUNCTION jess_occurrence_wake();")
