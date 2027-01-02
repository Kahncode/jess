"""
Gmail's automatic reply: what you allow, and what Jess did to it

Revision ID: 0139
Revises: 0138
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

revision: str = "0139"
down_revision: str | None = "0138"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REPLIES, TIES = "auto_replies", "auto_reply_ties"
_BEFORE = (
    "'calendars_list', 'events_read', 'jess_calendar', 'own_events_write', 'contacts_read',"
    " 'mail_read', 'mail_labels', 'mail_drafts', 'mail_send', 'mail_organize',"
    " 'drive_files', 'drive_meet', 'drive_read', 'drive_write'"
)
_AWAY = (
    "(starts_at IS NULL) = (ends_at IS NULL) AND (starts_on IS NULL) = (ends_on IS NULL)"
    " AND (starts_at IS NULL) <> (starts_on IS NULL)"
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
        created_at_column(),
        user_fk(REPLIES),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{REPLIES}")),
    )
    op.create_table(
        TIES,
        sa.Column("reply_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("calendar_id", sa.Text(), nullable=False),
        sa.Column("event_id", sa.Text(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.CheckConstraint(_AWAY, name=op.f(f"ck_{TIES}_away")),
        sa.ForeignKeyConstraint(
            ["reply_id"], [f"{REPLIES}.id"], name=op.f(f"fk_{TIES}_reply_id_{REPLIES}"), ondelete="CASCADE"
        ),
        user_fk(TIES),
        sa.PrimaryKeyConstraint("reply_id", name=op.f(f"pk_{TIES}")),
    )
    run_sql_script(protect_user_rows(REPLIES) + record_changes(REPLIES) + protect_user_rows(TIES))


def downgrade() -> None:
    op.drop_table(TIES)
    op.drop_table(REPLIES)
    _replace("mail", "mail OR NOT (mail_send OR mail_organize)")
    op.drop_column("connections", "mail_auto_reply")
    # What was granted for it means nothing to the release before
    op.execute("ALTER TABLE connections DISABLE TRIGGER record_change")
    op.execute("UPDATE connections SET granted = array_remove(granted, 'mail_auto_reply')")
    op.execute("ALTER TABLE connections ENABLE TRIGGER record_change")
    _replace("granted", f"granted <@ ARRAY[{_BEFORE}]")
