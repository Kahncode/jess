"""
The copy of the calendars: their events, where the reading of each is, and when each account is read next

They follow the provider, so no command writes them, and no change set tells the open screens: `jess_calendar_changed`
writes the event of the live stream instead.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    APP_ROLE,
    created_at_column,
    protect_user_rows,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROBLEMS = (
    "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'permission_missing', 'api_switched_off',"
    " 'refused_by_organization', 'rate_limited', 'unreachable', 'calendar_closed')"
)
READ_CHECKS = {"failures": "failures >= 0", "problem": PROBLEMS}
EVENT_CHECKS = {
    "ids": "length(external_id) BETWEEN 1 AND 1024",
    "when": (
        "(starts_at IS NULL) = (ends_at IS NULL) AND (starts_on IS NULL) = (ends_on IS NULL)"
        " AND (starts_at IS NULL) <> (starts_on IS NULL)"
    ),
    "order": "ends_at >= starts_at AND ends_on > starts_on",
    "status": "status IN ('confirmed', 'tentative')",
    "reply": "reply IN ('accepted', 'tentative', 'declined', 'waiting')",
    "kind": ("kind IN ('normal', 'out_of_office', 'focus_time', 'working_location', 'birthday', 'from_mail', 'other')"),
}
SYNC_CHECKS = {
    "covers": "covers_from < covers_to",
    "problem": PROBLEMS,
    "covered": "(last_read_at IS NULL) = (covers_from IS NULL) AND (covers_from IS NULL) = (covers_to IS NULL)",
}

FUNCTION = f"""
    -- The copy of the calendars changed: an event of the live stream, as a change set's (jess_record_event), for the
    -- transaction's user. Runs as the owner: the app account can't write events itself, and can say nothing but this
    CREATE FUNCTION jess_calendar_changed() RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    BEGIN
        INSERT INTO events (user_id, tx, tables)
        VALUES (jess_user_id(), pg_current_xact_id()::text::bigint, ARRAY['calendar_events']);
        PERFORM pg_notify('jess_events', jess_user_id()::text);
    END $$;
    REVOKE ALL ON FUNCTION jess_calendar_changed() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION jess_calendar_changed() TO {APP_ROLE};
"""


def _checks(table: str, checks: dict[str, str]) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in checks.items()]


def _calendar_fk(table: str) -> sa.ForeignKeyConstraint:
    name = op.f(f"fk_{table}_calendar_id_calendars")
    return sa.ForeignKeyConstraint(["calendar_id"], ["calendars.id"], name=name, ondelete="CASCADE")


def _times(*names: str) -> list[sa.Column]:
    return [sa.Column(name, sa.DateTime(timezone=True), nullable=True) for name in names]


def _plan_reads() -> None:
    op.alter_column("connection_reads", "last_read_at", nullable=True)
    now = sa.text("now()")
    op.add_column(
        "connection_reads", sa.Column("next_read_at", sa.DateTime(timezone=True), server_default=now, nullable=False)
    )
    op.add_column("connection_reads", sa.Column("failures", sa.Integer(), server_default="0", nullable=False))
    op.add_column("connection_reads", sa.Column("problem", sa.Text(), nullable=True))
    op.add_column("connection_reads", *_times("wait_until"))
    for name in ("next_read_at", "failures"):
        op.alter_column("connection_reads", name, server_default=None)
    for name, check in READ_CHECKS.items():
        op.create_check_constraint(op.f(f"ck_connection_reads_{name}"), "connection_reads", check)


def _create_events() -> None:
    op.create_table(
        "calendar_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("series_id", sa.Text(), nullable=True),
        sa.Column("uid", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("place", sa.Text(), nullable=False),
        *_times("starts_at", "ends_at"),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("busy", sa.Boolean(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("etag", sa.Text(), nullable=False),
        sa.Column("made_by_jess", sa.Boolean(), nullable=False),
        sa.Column("author", sa.Text(), nullable=True),
        sa.Column("untrusted", sa.Boolean(), server_default="true", nullable=False),
        created_at_column(),
        *_checks("calendar_events", EVENT_CHECKS),
        user_fk("calendar_events"),
        _calendar_fk("calendar_events"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calendar_events")),
        sa.UniqueConstraint("calendar_id", "external_id", name=op.f("uq_calendar_events_calendar_id_external_id")),
    )
    for column in ("starts_at", "starts_on"):
        op.create_index(op.f(f"ix_calendar_events_{column}"), "calendar_events", [column])


def _create_syncs() -> None:
    op.create_table(
        "calendar_syncs",
        sa.Column("calendar_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("token", sa.Text(), nullable=True),
        *_times("covers_from", "covers_to", "whole_read_at", "last_read_at"),
        sa.Column("problem", sa.Text(), nullable=True),
        *_checks("calendar_syncs", SYNC_CHECKS),
        user_fk("calendar_syncs"),
        _calendar_fk("calendar_syncs"),
        sa.PrimaryKeyConstraint("calendar_id", name=op.f("pk_calendar_syncs")),
    )


def upgrade() -> None:
    _plan_reads()
    _create_events()
    _create_syncs()
    run_sql_script(protect_user_rows("calendar_events") + protect_user_rows("calendar_syncs") + FUNCTION)


def downgrade() -> None:
    op.execute("DROP FUNCTION jess_calendar_changed()")
    op.drop_table("calendar_syncs")
    op.drop_table("calendar_events")
    for name in READ_CHECKS:
        op.drop_constraint(op.f(f"ck_connection_reads_{name}"), "connection_reads", type_="check")
    for name in ("wait_until", "problem", "failures", "next_read_at"):
        op.drop_column("connection_reads", name)
    op.execute("DELETE FROM connection_reads WHERE last_read_at IS NULL")
    op.alter_column("connection_reads", "last_read_at", nullable=False)
