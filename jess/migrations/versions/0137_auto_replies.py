"""
Gmail's automatic reply: what you allow, and what Jess did to it

Revision ID: 0137
Revises: 0136
Create Date: 2027-01-02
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

revision: str = "0137"
down_revision: str | None = "0136"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REPLIES = "auto_replies"
_BEFORE = (
    "'calendars_list', 'events_read', 'jess_calendar', 'own_events_write', 'contacts_read',"
    " 'mail_read', 'mail_labels', 'mail_drafts', 'mail_send', 'mail_organize',"
    " 'drive_files', 'drive_meet', 'drive_read', 'drive_write'"
)
_AWAY = (
    "(calendar_id IS NULL) = (event_id IS NULL)"
    " AND num_nonnulls(starts_at, ends_at, starts_on, ends_on) = CASE WHEN event_id IS NULL THEN 0 ELSE 2 END"
    " AND (starts_at IS NULL) = (ends_at IS NULL)"
)


def _replace(name: str, check: str) -> None:
    op.drop_constraint(op.f(f"ck_connections_{name}"), "connections", type_="check")
    op.create_check_constraint(op.f(f"ck_connections_{name}"), "connections", check)


def upgrade() -> None:
    op.add_column("connections", sa.Column("mail_auto_reply", sa.Boolean(), server_default="false", nullable=False))
    _replace("granted", f"granted <@ ARRAY[{_BEFORE}, 'mail_auto_reply']")
    _replace("mail", "mail OR NOT (mail_send OR mail_organize OR mail_auto_reply)")
    op.create_table(
        REPLIES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("effect_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("before", postgresql.JSONB(), nullable=False),
        sa.Column("after", postgresql.JSONB(), nullable=False),
        sa.Column("answers_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("calendar_id", sa.Text(), nullable=True),
        sa.Column("event_id", sa.Text(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("ends_on", sa.Date(), nullable=True),
        created_at_column(),
        sa.CheckConstraint(_AWAY, name=op.f(f"ck_{REPLIES}_away")),
        user_fk(REPLIES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{REPLIES}")),
    )
    run_sql_script(protect_user_rows(REPLIES) + record_changes(REPLIES))


def downgrade() -> None:
    op.drop_table(REPLIES)
    _replace("mail", "mail OR NOT (mail_send OR mail_organize)")
    op.drop_column("connections", "mail_auto_reply")
    # What was granted for it means nothing to the release before
    op.execute("ALTER TABLE connections DISABLE TRIGGER record_change")
    op.execute("UPDATE connections SET granted = array_remove(granted, 'mail_auto_reply')")
    op.execute("ALTER TABLE connections ENABLE TRIGGER record_change")
    _replace("granted", f"granted <@ ARRAY[{_BEFORE}]")
