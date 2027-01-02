"""
Gmail's automatic reply (D207).

- `auto_replies`: what Jess did to a mailbox's: one row for each time it set one or turned it off, gone once undone.
- `auto_reply_ties`: the time off each is for. Kept by what follows the time off, not by commands: it may be known after
  the reply is set, and the reply can still be undone.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

TIE_CHECKS = {
    # At times, or on whole days
    "away": (
        "(starts_at IS NULL) = (ends_at IS NULL) AND (starts_on IS NULL) = (ends_on IS NULL)"
        " AND (starts_at IS NULL) <> (starts_on IS NULL)"
    ),
}


class AutoReplyRow(Base):
    """Written by a command, with plain ids: the account may be gone since."""

    __tablename__ = "auto_replies"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The effect's line in the journal
    effect_id: Mapped[UUID] = mapped_column(Uuid)
    connection_id: Mapped[UUID] = mapped_column(Uuid)
    # The whole reply (`shared.reply_contract.AutoReply`) as it was, for the undo, and as Jess left it
    before: Mapped[dict[str, Any]] = mapped_column(JSONB)
    after: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Until when it answers. None: Jess turned it off
    answers_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class AutoReplyTie(Base):
    """By the time off's event (`time_off`), which may be gone since, and when that was then."""

    __tablename__ = "auto_reply_ties"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in TIE_CHECKS.items())

    reply_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("auto_replies.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    calendar_id: Mapped[str] = mapped_column(Text)
    event_id: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
