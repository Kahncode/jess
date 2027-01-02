"""What Jess did to a mailbox's automatic reply (D207): one row for each time it set one or turned it off, gone once undone."""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

AUTO_REPLY_CHECKS = {
    # Its time off is at times or on whole days, or there is none
    "away": (
        "(calendar_id IS NULL) = (event_id IS NULL)"
        " AND num_nonnulls(starts_at, ends_at, starts_on, ends_on) = CASE WHEN event_id IS NULL THEN 0 ELSE 2 END"
        " AND (starts_at IS NULL) = (ends_at IS NULL)"
    ),
}


class AutoReplyRow(Base):
    """Written by a command, with plain ids: the account or the time off may be gone since."""

    __tablename__ = "auto_replies"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in AUTO_REPLY_CHECKS.items())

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
    # The time off it is for, by its event (`time_off`), and when that was then
    calendar_id: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created_at_column()
