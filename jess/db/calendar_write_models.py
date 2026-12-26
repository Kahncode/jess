"""
What Jess writes in your calendars (tech §3.6, §5.1).

- `jess_calendars`: which calendar is this instance's own, written by commands. By the provider's ids, so it outlives the
  account's connection: removed and connected again, the same calendar is found.
- `calendar_writes`: each write, noted before it is made, so one that was cut short is found and checked. Written once a
  change set holds it, it is also what its undo puts back. Its own history: no command writes it (D79).
- `event_changes`: what Jess did to your own events, one row each, written by commands: gone once undone.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

JESS_CALENDAR_CHECKS = {
    "provider": "provider IN ('google')",
    "ids": "length(account_id) BETWEEN 1 AND 255 AND length(external_id) BETWEEN 1 AND 1024",
}
WRITE_CHECKS = {
    "state": "state IN ('open', 'done', 'taken_back', 'left')",
    "done": "(state = 'done') = (change_set_id IS NOT NULL)",
    "content": "before IS NOT NULL OR after IS NOT NULL",
}


class JessCalendarRow(Base):
    __tablename__ = "jess_calendars"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in JESS_CALENDAR_CHECKS.items()),
        # One for each instance
        UniqueConstraint("user_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    provider: Mapped[str] = mapped_column(Text)
    # The provider's stable id of the account that has it
    account_id: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)
    # The connection you chose for a new one, once its account was removed. Until that one is made, this one is kept
    moving_to: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()


class CalendarWrite(Base):
    __tablename__ = "calendar_writes"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in WRITE_CHECKS.items()),
        Index("ix_calendar_writes_change_set_id", "change_set_id"),
        Index("ix_calendar_writes_event_id", "event_id"),
        Index("ix_calendar_writes_check_at", "check_at", postgresql_where=text("state = 'open'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The writes made together, all or none, in this order
    set_id: Mapped[UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text)
    change_set_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("change_sets.id"))
    # The provider's stable id of the account it goes through
    account_id: Mapped[str] = mapped_column(Text)
    calendar_id: Mapped[str] = mapped_column(Text)
    main: Mapped[bool] = mapped_column(Boolean)
    # An event of yours, not one Jess created: only your yes, a rule or your undo changes it (D119)
    yours: Mapped[bool] = mapped_column(Boolean, server_default="false")
    event_id: Mapped[str] = mapped_column(Text)
    # What the event said (`EventContent`), to put back as it is; None: it wasn't there, or was deleted
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The versions around the write; the last None until it is done, or for a deletion
    etag_before: Mapped[str | None] = mapped_column(Text)
    etag_after: Mapped[str | None] = mapped_column(Text)
    # While open: when to check it against the provider, should whoever writes it be gone. Taken back or left: as long
    # after that, so a copy of the calendar read before it isn't relied on
    check_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class EventChangeRow(Base):
    __tablename__ = "event_changes"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # A plain tag: the effect's line in the journal
    effect_id: Mapped[UUID] = mapped_column(Uuid)
    # The provider's ids
    calendar_id: Mapped[str] = mapped_column(Text)
    event_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
