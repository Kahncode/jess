"""
Mail: what you allow in each mailbox, where its reading is, and the little Jess keeps of an email

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jess.migrations.user_data import created_at_column, protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BEFORE = "'calendars_list', 'events_read', 'jess_calendar', 'own_events_write', 'contacts_read'"
_MAIL = "'mail_read', 'mail_labels', 'mail_drafts', 'mail_send', 'mail_organize'"
_IDS = "length(external_id) BETWEEN 1 AND 255 AND length(thread_id) BETWEEN 1 AND 255"
_CHECKS = {
    "mailboxes": {
        "failures": "failures >= 0",
        "problem": (
            "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'permission_missing', 'api_switched_off',"
            " 'refused_by_organization', 'rate_limited', 'unreachable', 'calendar_closed')"
        ),
        "can_send": "can_send IN ('no', 'yes', 'not_verified')",
        "position": "length(position) BETWEEN 1 AND 100 AND (position IS NULL) = (complete_at IS NULL)",
    },
    "mail_labels": {
        "label": "label IN ('task', 'manage', 'follow')",
        "external_id": "length(external_id) BETWEEN 1 AND 255",
    },
    "emails": {
        "ids": _IDS,
        "sender": "length(sender) BETWEEN 1 AND 320 AND length(sender_name) <= 200",
        "subject": "length(subject) <= 1000",
    },
    "mail_drafts": {"ids": _IDS},
}
_CHOICES = ("mail", "mail_send", "mail_organize")


def _create(table: str, *columns: sa.schema.SchemaItem) -> None:
    op.create_table(
        table,
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        user_id_column(),
        *columns,
        *(sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in _CHECKS[table].items()),
        user_fk(table),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["connections.id"],
            name=op.f(f"fk_{table}_connection_id_connections"),
            ondelete="CASCADE",
        ),
    )
    run_sql_script(protect_user_rows(table))


def _text(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _time(name: str, *, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _own_id(table: str) -> tuple[sa.schema.SchemaItem, ...]:
    """The columns and keys of a table with a row for each thing of the provider's."""
    return (
        sa.Column("id", sa.Uuid(), nullable=False),
        _text("external_id"),
        _text("thread_id"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("connection_id", "external_id", name=op.f(f"uq_{table}_connection_id_external_id")),
    )


def _allow(permissions: str) -> None:
    op.drop_constraint(op.f("ck_connections_granted"), "connections")
    op.create_check_constraint(op.f("ck_connections_granted"), "connections", f"granted <@ ARRAY[{permissions}]")


def _create_emails() -> None:
    addresses = (
        sa.Column(name, postgresql.ARRAY(sa.Text()), nullable=False) for name in ("to_addresses", "cc_addresses")
    )
    _create(
        "emails",
        *_own_id("emails"),
        _time("at"),
        _text("sender", nullable=True),
        _text("sender_name"),
        *addresses,
        _text("subject"),
        sa.Column("sent", sa.Boolean(), nullable=False),
        sa.Column("untrusted", sa.Boolean(), server_default="true", nullable=False),
        created_at_column(),
    )
    op.create_index(op.f("ix_emails_at"), "emails", ["at"])
    op.create_index("ix_emails_connection_id_thread_id", "emails", ["connection_id", "thread_id"])


def upgrade() -> None:
    _allow(f"{_BEFORE}, {_MAIL}")
    for name in _CHOICES:
        op.add_column("connections", sa.Column(name, sa.Boolean(), server_default="false", nullable=False))
    op.create_check_constraint(op.f("ck_connections_mail"), "connections", "mail OR NOT (mail_send OR mail_organize)")
    _create(
        "mailboxes",
        _text("position", nullable=True),
        _time("complete_at", nullable=True),
        _time("next_read_at"),
        sa.Column("failures", sa.Integer(), nullable=False),
        _text("problem", nullable=True),
        _text("can_send", nullable=True),
        sa.PrimaryKeyConstraint("connection_id", name=op.f("pk_mailboxes")),
    )
    _create(
        "mail_labels",
        _text("label"),
        _text("external_id"),
        sa.PrimaryKeyConstraint("connection_id", "label", name=op.f("pk_mail_labels")),
    )
    _create_emails()
    _create("mail_drafts", *_own_id("mail_drafts"), _text("version"), created_at_column())


def downgrade() -> None:
    for table in ("mail_drafts", "emails", "mail_labels", "mailboxes"):
        op.drop_table(table)
    op.drop_constraint(op.f("ck_connections_mail"), "connections")
    # What was granted for mail means nothing to the release before
    op.execute("ALTER TABLE connections DISABLE TRIGGER record_change")
    kept = f"ARRAY(SELECT each FROM unnest(granted) each WHERE each NOT IN ({_MAIL}))"
    op.execute(f"UPDATE connections SET granted = {kept}")
    op.execute("ALTER TABLE connections ENABLE TRIGGER record_change")
    for name in reversed(_CHOICES):
        op.drop_column("connections", name)
    _allow(_BEFORE)
