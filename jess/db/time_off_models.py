"""
When you are off (features §7b, tech §3.11).

- `time_off`: each period you are off in a space, tied to the event that says when. By the provider's ids, so it outlives
  the copy of the event. Written by commands.
- `time_off_yeses`: what you allowed at one time during it, one thing at a time.
- `time_off_offers`: the periods Jess proposed rules for by itself. Kept by its job, not by commands.
- `time_off_asks`: whether a task is of a kind that may ask, as a model said. Kept by its job, not by commands.
- `holiday_calendars`: the public holidays calendars you said count, or don't. One you said nothing of counts.
- `holidays_left_out`: the holidays of one you don't respect, by name, so next year's is left out too.
- `holidays_worked`: the dates you work although they are a holiday.
- `time_off_looks`: what a model said of your ordinary events that may be time off. Kept by its job, not by commands.
"""

from datetime import date, datetime
from typing import Any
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
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

TIME_OFF_CHECKS = {
    "ids": "length(calendar_id) BETWEEN 1 AND 1024 AND length(event_id) BETWEEN 1 AND 1024",
    # At times, or on whole days
    "when": (
        "(starts_at IS NULL) = (ends_at IS NULL) AND (starts_on IS NULL) = (ends_on IS NULL)"
        " AND (starts_at IS NULL) <> (starts_on IS NULL)"
    ),
    "order": "ends_at > starts_at AND ends_on > starts_on",
    "description": "length(description) <= 2000",
    "confirmed": "rules IS NOT NULL OR NOT confirmed",
}
YES_CHECKS = {"order": "ends_at > starts_at"}
TRIES_CHECKS = {"tries": "tries > 0"}
HOLIDAY_CHECKS = {"calendar": "length(calendar_id) BETWEEN 1 AND 1024"}
LOOK_CHECKS = {"ids": TIME_OFF_CHECKS["ids"], "tries": "tries > 0"}
LEFT_OUT_CHECKS = HOLIDAY_CHECKS | {"name": "length(name) BETWEEN 1 AND 1024"}


class TimeOff(Base):
    __tablename__ = "time_off"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in TIME_OFF_CHECKS.items()),
        # An event may be for several spaces: work and personal
        UniqueConstraint("user_id", "calendar_id", "event_id", "space_id"),
        Index("ix_time_off_space_id", "space_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"))
    # Its event at the provider, which decides when it is
    calendar_id: Mapped[str] = mapped_column(Text)
    event_id: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    starts_on: Mapped[date | None] = mapped_column(Date)
    # The day after the last one
    ends_on: Mapped[date | None] = mapped_column(Date)
    # When it ended, before its event said: the event was deleted meanwhile, or cut short to a time already past
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What is fine during it, in your words
    description: Mapped[str] = mapped_column(Text, server_default="")
    # What code made of them (`jess.commands.time_off.rules.TimeOffRules`). None: fully off
    rules: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Until you say yes to the rules, fully off
    confirmed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Its event's when you confirmed them, as the event may be gone from the copy when the next one like it comes
    title: Mapped[str] = mapped_column(Text, server_default="")
    created_at: Mapped[datetime] = created_at_column()


class TimeOffYes(Base):
    """Your yes to this very thing at this very time, while its space is off."""

    __tablename__ = "time_off_yeses"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in YES_CHECKS.items()),
        Index("ix_time_off_yeses_item_id", "item_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class TimeOffOffer(Base):
    __tablename__ = "time_off_offers"
    __table_args__ = (*(CheckConstraint(check, name=name) for name, check in TRIES_CHECKS.items()),)

    # The time off's, which may be gone since
    time_off_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # It raised its card, or found nothing to ask
    done: Mapped[bool] = mapped_column(Boolean, server_default=false())
    tries: Mapped[int] = mapped_column(Integer, server_default="1")
    tried_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TimeOffAsk(Base):
    """Whether the task is of this kind of thing, by its title: answered once for each title and kind."""

    __tablename__ = "time_off_asks"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in TRIES_CHECKS.items()),
        UniqueConstraint("user_id", "item_id", "words"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    # The kind's, as your rules say it, and the title it was asked with
    words: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    # None: the model didn't answer
    is_it: Mapped[bool | None] = mapped_column(Boolean)
    tries: Mapped[int] = mapped_column(Integer, server_default="1")
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class HolidayCalendar(Base):
    __tablename__ = "holiday_calendars"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in HOLIDAY_CHECKS.items()),
        UniqueConstraint("user_id", "calendar_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    calendar_id: Mapped[str] = mapped_column(Text)
    is_on: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class HolidayLeftOut(Base):
    __tablename__ = "holidays_left_out"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in LEFT_OUT_CHECKS.items()),
        UniqueConstraint("user_id", "calendar_id", "name"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    calendar_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class HolidayWorked(Base):
    __tablename__ = "holidays_worked"
    __table_args__ = (UniqueConstraint("user_id", "day"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    day: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = created_at_column()


class TimeOffLook(Base):
    """
    Whether an ordinary event of yours looks like time off: asked of a model once for each title (`time_off.found`).

    Kept by the job that asks, so no command writes it.
    """

    __tablename__ = "time_off_looks"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in LOOK_CHECKS.items()),
        UniqueConstraint("user_id", "calendar_id", "event_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    calendar_id: Mapped[str] = mapped_column(Text)
    event_id: Mapped[str] = mapped_column(Text)
    # The title it was asked with
    title: Mapped[str] = mapped_column(Text)
    # None: the model didn't answer
    looks_off: Mapped[bool | None] = mapped_column(Boolean)
    tries: Mapped[int] = mapped_column(Integer, server_default="1")
    looked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
