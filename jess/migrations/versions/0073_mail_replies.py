"""
Drafts that follow what becomes of them, and the replies asked about

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SOURCES = "run_sources"
_KIND = (
    "(kind = 'item') = (item_id IS NOT NULL) AND (kind = 'event') = (event_id IS NOT NULL)"
    " AND (kind = 'event') = (calendar_id IS NOT NULL) AND (kind = 'page') = (page IS NOT NULL)"
)
_ONCE = ("run_id", "item_id", "calendar_id", "event_id", "page")
_OLD, _NEW = (
    sa.schema.conv("uq_run_sources_run_id_item_id_calendar_id_event_id_page"),
    sa.schema.conv("uq_run_sources_once"),
)


def upgrade() -> None:
    columns = (
        sa.Column("run_id", sa.Uuid()),
        sa.Column("chat_id", sa.Uuid()),
        sa.Column("email_id", sa.Uuid()),
        sa.Column("part_id", sa.Uuid()),
        sa.Column("wrote", sa.Text(), server_default="", nullable=False),
        sa.Column("seen_version", sa.Text()),
        sa.Column("shown", JSONB()),
        sa.Column("state", sa.Text(), server_default="open", nullable=False),
        sa.Column("effect_id", sa.Uuid()),
        sa.Column("sent_id", sa.Text()),
    )
    for each in columns:
        op.add_column("mail_drafts", each)
    op.create_foreign_key(
        op.f("fk_mail_drafts_email_id_emails"), "mail_drafts", "emails", ["email_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index(op.f("ix_mail_drafts_email_id"), "mail_drafts", ["email_id"])
    op.create_check_constraint(op.f("ck_mail_drafts_state"), "mail_drafts", "state IN ('open', 'sending', 'sent')")
    op.add_column("sorted_emails", sa.Column("reply_asked_at", sa.DateTime(timezone=True)))
    op.add_column("sorted_emails", sa.Column("reply_run_id", sa.Uuid()))
    op.create_index(op.f("ix_sorted_emails_reply_run_id"), "sorted_emails", ["reply_run_id"])
    op.add_column(_SOURCES, sa.Column("connection_id", sa.Uuid()))
    op.add_column(_SOURCES, sa.Column("thread_id", sa.Text()))
    _hold_sources(
        f"{_KIND} AND (kind = 'thread') = (thread_id IS NOT NULL) AND (kind = 'thread') = (connection_id IS NOT NULL)"
        " AND kind IN ('item', 'event', 'page', 'thread')",
        _OLD,
        _NEW,
        (*_ONCE, "connection_id", "thread_id"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM run_sources WHERE kind = 'thread'")
    _hold_sources(f"{_KIND} AND kind IN ('item', 'event', 'page')", _NEW, _OLD, _ONCE)
    op.drop_column(_SOURCES, "thread_id")
    op.drop_column(_SOURCES, "connection_id")
    op.drop_index(op.f("ix_sorted_emails_reply_run_id"), "sorted_emails")
    op.drop_column("sorted_emails", "reply_run_id")
    op.drop_column("sorted_emails", "reply_asked_at")
    op.drop_constraint(op.f("ck_mail_drafts_state"), "mail_drafts")
    op.drop_index(op.f("ix_mail_drafts_email_id"), "mail_drafts")
    for name in (
        "sent_id",
        "effect_id",
        "state",
        "shown",
        "seen_version",
        "wrote",
        "part_id",
        "email_id",
        "chat_id",
        "run_id",
    ):
        op.drop_column("mail_drafts", name)


def _hold_sources(kind: str, old: str, new: str, once: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_run_sources_kind"), _SOURCES)
    op.create_check_constraint(op.f("ck_run_sources_kind"), _SOURCES, kind)
    op.drop_constraint(old, _SOURCES)
    op.create_unique_constraint(new, _SOURCES, list(once), postgresql_nulls_not_distinct=True)
