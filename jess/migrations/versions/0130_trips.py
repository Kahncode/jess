"""
Trips, and the one clock that follows you: where you are at a moment, for your reminders and what the database reads

Revision ID: 0130
Revises: 0129
Create Date: 2027-01-02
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

revision: str = "0130"
down_revision: str | None = "0129"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SQL = Path(__file__).parents[1] / "sql"
TRIPS, EVENTS, LOOKS = "trips", "trip_events", "trip_looks"
TRIP_CHECKS = {
    "place": "place = btrim(place) AND length(place) BETWEEN 1 AND 80",
    "time_zone": "length(time_zone) BETWEEN 1 AND 64",
    "order": "ends_at > starts_at",
    "base_address": "length(base_address) BETWEEN 1 AND 500",
}
EVENT_CHECKS = {"part": "part IN ('goes', 'stays', 'returns')", "order": "ends_at >= starts_at"}
LOOK_CHECKS = {"digest": "digest ~ '^[0-9a-f]{64}$'"}


def _checks(table: str, checks: dict[str, str]) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{key}")) for key, check in checks.items()]


def _moment(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        TRIPS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("place", sa.Text(), nullable=False),
        sa.Column("time_zone", sa.Text(), nullable=False),
        sa.Column("home_time", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        _moment("starts_at"),
        _moment("ends_at", nullable=True),
        sa.Column("base_address", sa.Text(), nullable=True),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("untrusted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        created_at_column(),
        *_checks(TRIPS, TRIP_CHECKS),
        user_fk(TRIPS),
        item_fk(TRIPS, "project_id"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trips")),
    )
    op.create_index(op.f("ix_trips_project_id"), TRIPS, ["project_id"])
    op.create_table(
        EVENTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("trip_id", sa.Uuid(), nullable=False),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("part", sa.Text(), nullable=False),
        _moment("starts_at"),
        _moment("ends_at"),
        *_checks(EVENTS, EVENT_CHECKS),
        user_fk(EVENTS),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], name=op.f("fk_trip_events_trip_id_trips")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trip_events")),
        sa.UniqueConstraint("event_id", name=op.f("uq_trip_events_event_id")),
    )
    op.create_index(op.f("ix_trip_events_trip_id"), EVENTS, ["trip_id"])
    op.create_table(
        LOOKS,
        sa.Column("event_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("digest", sa.Text(), nullable=False),
        _moment("looked_at"),
        *_checks(LOOKS, LOOK_CHECKS),
        user_fk(LOOKS),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["calendar_events.id"],
            name=op.f("fk_trip_looks_event_id_calendar_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_trip_looks")),
    )
    for table in (TRIPS, EVENTS):
        run_sql_script(protect_user_rows(table) + record_changes(table))
    run_sql_script(protect_user_rows(LOOKS))
    op.add_column("reminders", sa.Column("last_local", sa.DateTime(), nullable=True))
    run_sql_script((SQL / "0130_trips.sql").read_text(encoding="utf-8"))


def downgrade() -> None:
    run_sql_script(_reminder_moment_before())
    for table in (LOOKS, EVENTS, TRIPS):
        op.drop_table(table)
    op.drop_column("reminders", "last_local")
    run_sql_script("""
        DROP FUNCTION jess_your_day(timestamptz);
        DROP FUNCTION jess_your_moment(timestamp);
        DROP FUNCTION jess_zone_at(timestamptz);
    """)


def _reminder_moment_before() -> str:
    """As revision 0016 wrote it."""
    written = (SQL / "0016_reminders.sql").read_text(encoding="utf-8")
    starts = written.index("CREATE FUNCTION jess_reminder_moment")
    end = "END $$;"
    return written[starts : written.index(end, starts) + len(end)].replace("CREATE", "CREATE OR REPLACE", 1)
