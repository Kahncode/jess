"""
Repeating series and their occurrences (tech §3.2, D55, D56).

- `series`: how an item repeats, on a schedule (an RRULE, its start, its local times and a time-zone mode) or some time
  after it was last done (an interval). One active series per item; a stopped one stays, with its history.
- `occurrences`: each time it comes, created a few weeks ahead. An occurrence is not an item: moving, skipping or
  changing one changes only its row. Each open one is a wake of the time engine (`wakes.occurrence_id`), kept by a
  database trigger, undo included.
"""

from datetime import date, datetime, time
from uuid import UUID

from sqlalchemy import ARRAY, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Text, Time, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

SERIES_CHECKS = {
    "kind": "kind IN ('schedule', 'after_done')",
    "repeat": (
        "CASE kind WHEN 'schedule' THEN rule IS NOT NULL AND if_missed IS NOT NULL AND every IS NULL AND unit IS NULL"
        " ELSE rule IS NULL AND if_missed IS NULL AND every IS NOT NULL AND unit IS NOT NULL END"
    ),
    "rule": "length(rule) BETWEEN 1 AND 500",
    "every": "every BETWEEN 1 AND 1000",
    "unit": "unit IN ('days', 'weeks', 'months', 'years')",
    "zone_mode": "zone_mode IN ('follows_me', 'fixed')",
    "time_zone": "(zone_mode = 'fixed') = (time_zone IS NOT NULL) AND length(time_zone) BETWEEN 1 AND 64",
    "if_missed": "if_missed IN ('still_needed', 'skip')",
    "times": (
        "array_position(times, NULL) IS NULL AND cardinality(times) <= CASE kind WHEN 'schedule' THEN 24 ELSE 1 END"
    ),
}
OCCURRENCE_CHECKS = {
    "status": "status IN ('open', 'done', 'missed', 'skipped')",
    "exception": "exception IN ('moved', 'changed')",
    "done_at": "(status = 'done') = (done_at IS NOT NULL)",
    "window": "earliest <= ideal AND ideal <= latest AND earliest <= latest",
}


class Series(Base):
    """How an item repeats. `stopped_at` is set once it stops: the item then repeats no more, and keeps its past."""

    __tablename__ = "series"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in SERIES_CHECKS.items()),
        # One active series per item
        Index("uq_series_item_id", "item_id", unique=True, postgresql_where=text("stopped_at IS NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    kind: Mapped[str] = mapped_column(Text)
    # On a schedule: an RFC 5545 RRULE without its start or time of day (`jess.commands.series.rules`)
    rule: Mapped[str | None] = mapped_column(Text)
    # After it was last done: every so many units
    every: Mapped[int | None] = mapped_column(Integer)
    unit: Mapped[str | None] = mapped_column(Text)
    # The first date of a schedule; of an interval, the first one's
    starts_on: Mapped[date] = mapped_column(Date)
    # The local times it comes at on each of its days, in order, one at most for an interval; none: sometime that day
    times: Mapped[list[time]] = mapped_column(ARRAY(Time))
    # Follows me: the user's current zone (the home zone until trips, M17); fixed: `time_zone`
    zone_mode: Mapped[str] = mapped_column(Text)
    time_zone: Mapped[str | None] = mapped_column(Text)
    # On a schedule: what a missed one does
    if_missed: Mapped[str | None] = mapped_column(Text)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class Occurrence(Base):
    """
    One time a series comes: when it's due, its window, its status, and whether it was moved or changed alone.

    `scheduled_on` and `scheduled_time` are the day and the time the series gave it, which a move keeps: together they
    tell it apart from the others. `due_on` and `due_time` are when it's due now, in the series' zone, and `due_at`
    that moment in UTC (the day's start when it has no time).
    """

    __tablename__ = "occurrences"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in OCCURRENCE_CHECKS.items()),
        Index("ix_occurrences_series_id_due_at", "series_id", "due_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    series_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("series.id"))
    scheduled_on: Mapped[date] = mapped_column(Date)
    scheduled_time: Mapped[time | None] = mapped_column(Time)
    due_on: Mapped[date] = mapped_column(Date)
    due_time: Mapped[time | None] = mapped_column(Time)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The flexible window the solver places it in (M5): earliest, ideal and latest
    earliest: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ideal: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    latest: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, server_default="open")
    exception: Mapped[str | None] = mapped_column(Text)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
