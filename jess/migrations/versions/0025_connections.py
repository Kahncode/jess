"""
Connected accounts and their calendars, and the kind of secret their app's client ID and secret are

`connections` and `calendars` are user data, written by commands; `connection_reads` is the reads' own.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-24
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

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "'oauth_token', 'api_key', 'website_login', 'card', 'bot_token', 'heartbeat_url', 'bucket_key'"
PROBLEMS = (
    "('not_signed_in', 'sign_in_ended', 'client_refused', 'permission_missing', 'api_switched_off',"
    " 'refused_by_organization')"
)
PERMISSIONS = "ARRAY['calendars_list', 'events_read', 'jess_calendar', 'own_events_write', 'contacts_read']"
CONNECTION_CHECKS = {
    "provider": "provider IN ('google')",
    "kind": "kind IN ('personal', 'work')",
    "name": "length(name) BETWEEN 1 AND 320",
    "account": "length(account_id) BETWEEN 1 AND 255 AND (account_id IS NULL) = (project IS NULL)",
    "granted": f"granted <@ {PERMISSIONS}",
    "health": "health IN ('working', 'broken') AND (health = 'broken') = (problem IS NOT NULL)",
    "problem": f"problem IN {PROBLEMS}",
}
CALENDAR_CHECKS = {
    "text": "length(external_id) BETWEEN 1 AND 1024 AND length(name) BETWEEN 1 AND 200",
    "color": "color ~ '^#[0-9a-f]{6}$'",
    "role": "role IN ('owner', 'writer', 'reader', 'free_busy')",
}


def _set_kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_secrets_kind"), "secrets", type_="check")
    op.create_check_constraint(op.f("ck_secrets_kind"), "secrets", f"kind IN ({kinds})")


def _checks(table: str, checks: dict[str, str]) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in checks.items()]


def _create_connections() -> None:
    op.create_table(
        "connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("granted", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("project", sa.Text(), nullable=True),
        sa.Column("health", sa.Text(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=True),
        created_at_column(),
        *_checks("connections", CONNECTION_CHECKS),
        user_fk("connections"),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], name=op.f("fk_connections_space_id_spaces")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connections")),
        sa.UniqueConstraint(
            "user_id", "provider", "account_id", name=op.f("uq_connections_user_id_provider_account_id")
        ),
    )
    op.create_index(op.f("ix_connections_space_id"), "connections", ["space_id"])
    op.create_table(
        "connection_reads",
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f("fk_connection_reads_connection_id_connections"),
            ondelete="CASCADE",
        ),
        user_fk("connection_reads"),
        sa.PrimaryKeyConstraint("connection_id", name=op.f("pk_connection_reads")),
    )


def _create_calendars() -> None:
    op.create_table(
        "calendars",
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("color", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("main", sa.Boolean(), nullable=False),
        created_at_column(),
        *_checks("calendars", CALENDAR_CHECKS),
        user_fk("calendars"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["connections.id"], name=op.f("fk_calendars_connection_id_connections")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calendars")),
        sa.UniqueConstraint("connection_id", "external_id", name=op.f("uq_calendars_connection_id_external_id")),
    )
    op.create_index(
        "uq_calendars_connection_id_main",
        "calendars",
        ["connection_id"],
        unique=True,
        postgresql_where=sa.text("main"),
    )


def upgrade() -> None:
    _set_kinds(f"{KINDS}, 'oauth_client'")
    _create_connections()
    _create_calendars()
    recorded = "".join(protect_user_rows(table) + record_changes(table) for table in ("connections", "calendars"))
    run_sql_script(recorded + protect_user_rows("connection_reads"))


def downgrade() -> None:
    op.drop_table("calendars")
    op.drop_table("connection_reads")
    op.drop_table("connections")
    _set_kinds(KINDS)
