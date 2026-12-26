"""
Sorting mail: what each email came to, your corrections, and what is found in one proposed as from any outside material

Revision ID: 0064
Revises: 0063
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

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECKS = {
    "sorted_emails": {
        "outcome": "outcome IN ('sorted', 'held_back', 'unreadable', 'gone')",
        "needs_you": "(outcome = 'sorted') = (needs_you IS NOT NULL)",
        "calls_for": "calls_for <@ ARRAY['reply', 'task', 'meeting', 'arrived']",
        "digest": "(outcome = 'held_back') = (digest IS NOT NULL) AND digest ~ '^[0-9a-f]{64}$'",
        "label": "length(label) BETWEEN 1 AND 255",
    },
    "mail_corrections": {
        "sender": "length(sender) BETWEEN 1 AND 320 AND length(sender_name) <= 200",
        "subject": "length(subject) <= 1000",
    },
}
_SOURCES = "'pasted', 'picture', 'shared'"


def _checks(table: str) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(check, name=op.f(f"ck_{table}_{name}")) for name, check in _CHECKS[table].items()]


def _sources(more: str, content: str) -> None:
    """Where outside material comes from, and what a capture of each holds."""
    for table, name, check in (
        ("captures", "source", f"source IN ('typed', 'voice', {_SOURCES}{more})"),
        ("captures", "content", f"text IS NOT NULL OR media_type IS NOT NULL{content}"),
        ("proposal_answers", "source", f"source IN ({_SOURCES}{more})"),
    ):
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, check)


def _create_sorted() -> None:
    table = "sorted_emails"
    op.create_table(
        table,
        sa.Column("email_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("needs_you", sa.Boolean(), nullable=True),
        sa.Column("calls_for", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("archive", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        sa.Column("archive_asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("label_asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("digest", sa.Text(), nullable=True),
        sa.Column("capture_id", sa.Uuid(), nullable=True),
        sa.Column("sorted_at", sa.DateTime(timezone=True), nullable=False),
        *_checks(table),
        user_fk(table),
        sa.ForeignKeyConstraint(
            ["email_id"], ["emails.id"], name=op.f(f"fk_{table}_email_id_emails"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["capture_id"], ["captures.id"], name=op.f(f"fk_{table}_capture_id_captures"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("email_id", name=op.f(f"pk_{table}")),
    )
    for column in ("capture_id", "sorted_at"):
        op.create_index(op.f(f"ix_{table}_{column}"), table, [column])
    run_sql_script(protect_user_rows(table))


def _create_corrections() -> None:
    table = "mail_corrections"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("email_id", sa.Uuid(), nullable=False),
        sa.Column("matters", sa.Boolean(), nullable=False),
        sa.Column("sender", sa.Text(), nullable=True),
        sa.Column("sender_name", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        created_at_column(),
        *_checks(table),
        user_fk(table),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["connections.id"], name=op.f(f"fk_{table}_connection_id_connections")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.UniqueConstraint("email_id", name=op.f(f"uq_{table}_email_id")),
    )
    op.create_index(op.f(f"ix_{table}_connection_id"), table, ["connection_id"])
    run_sql_script(protect_user_rows(table) + record_changes(table))


def upgrade() -> None:
    _sources(", 'mail'", " OR source = 'mail'")
    op.add_column("mailboxes", sa.Column("sorting_run_id", sa.Uuid(), nullable=True))
    _create_sorted()
    _create_corrections()


def downgrade() -> None:
    op.drop_table("mail_corrections")
    op.drop_table("sorted_emails")
    op.drop_column("mailboxes", "sorting_run_id")
    # What was found in mail means nothing to the release before
    recorded = ("proposal_answers", "capture_things")
    for table in recorded:
        op.execute(f"ALTER TABLE {table} DISABLE TRIGGER record_change")
    op.execute("DELETE FROM captures WHERE source = 'mail'")
    op.execute("DELETE FROM proposal_answers WHERE source = 'mail'")
    for table in recorded:
        op.execute(f"ALTER TABLE {table} ENABLE TRIGGER record_change")
    _sources("", "")
