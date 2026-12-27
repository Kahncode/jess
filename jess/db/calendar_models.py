"""
The copy of your calendars (tech §2.3, D68): what each one holds, from 30 days back to 12 months ahead.

Both tables follow the provider, which stays the source of truth, so no command writes them (D77): undoing a sync would
make the copy wrong.

- `calendar_events`: the events, a repeating one as its single dates.
- `calendar_syncs`: where the reading of each calendar is: its token, what its copy covers, and what stopped it.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

EVENT_CHECKS = {
    "ids": "length(external_id) BETWEEN 1 AND 1024",
    # At times, or on whole days
    "when": (
        "(starts_at IS NULL) = (ends_at IS NULL) AND (starts_on IS NULL) = (ends_on IS NULL)"
        " AND (starts_at IS NULL) <> (starts_on IS NULL)"
    ),
    "order": "ends_at >= starts_at AND ends_on > starts_on",
    "status": "status IN ('confirmed', 'tentative')",
    "reply": "reply IN ('accepted', 'tentative', 'declined', 'waiting')",
    "link": "link ~ '^https://' AND length(link) <= 2048",
    "kind": ("kind IN ('normal', 'out_of_office', 'focus_time', 'working_location', 'birthday', 'from_mail', 'other')"),
}
SYNC_CHECKS = {
    "covers": "covers_from < covers_to",
    "problem": (
        "problem IN ('not_signed_in', 'sign_in_ended', 'client_refused', 'permission_missing', 'api_switched_off',"
        " 'refused_by_organization', 'rate_limited', 'unreachable', 'calendar_closed')"
    ),
    "changes": "changes >= 0",
    "covered": "(last_read_at IS NULL) = (covers_from IS NULL) AND (covers_from IS NULL) = (covers_to IS NULL)",
}


class CalendarEventRow(Base):
    __tablename__ = "calendar_events"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in EVENT_CHECKS.items()),
        UniqueConstraint("calendar_id", "external_id"),
        Index("ix_calendar_events_starts_at", "starts_at"),
        Index("ix_calendar_events_starts_on", "starts_on"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    calendar_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("calendars.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(Text)
    # The repeating event it is a date of
    series_id: Mapped[str | None] = mapped_column(Text)
    # One meeting has the same in every calendar
    uid: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    place: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    starts_on: Mapped[date | None] = mapped_column(Date)
    # The day after the last one
    ends_on: Mapped[date | None] = mapped_column(Date)
    busy: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(Text)
    # Your answer, None when you aren't invited
    reply: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    etag: Mapped[str] = mapped_column(Text)
    made_by_jess: Mapped[bool] = mapped_column(Boolean)
    # Its page at the provider
    link: Mapped[str | None] = mapped_column(Text)
    # The address of who wrote it, None when unknown
    author: Mapped[str | None] = mapped_column(Text)
    # The addresses of its other guests who didn't decline
    guests: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # Its title, description and place may be someone else's words (tech §1.3)
    untrusted: Mapped[bool] = mapped_column(Boolean, server_default="true")
    created_at: Mapped[datetime] = created_at_column()


class CalendarSync(Base):
    __tablename__ = "calendar_syncs"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in SYNC_CHECKS.items())

    calendar_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("calendars.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # What the next read of the changes starts from, None: the next one is whole
    token: Mapped[str | None] = mapped_column(Text)
    # The period of the last whole read. An event outside it isn't kept
    covers_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    covers_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    whole_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Whole or its changes. None: never yet
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What stopped the last read, None once one worked
    problem: Mapped[str | None] = mapped_column(Text)
    # How many changes its reads found so far: the same number, the same events, but for those the days bring in or out
    changes: Mapped[int] = mapped_column(Integer, server_default="0")
