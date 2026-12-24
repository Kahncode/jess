"""
The tables later milestones fill (tech §2.2): measures and their readings, item windows, planned blocks.

No command writes them yet.
"""

from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, SmallInteger, Text, Time, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


def _item_id() -> Mapped[UUID]:
    return mapped_column(Uuid, ForeignKey("items.id"), index=True)


class Measure(Base):
    """A KPI of an item, with its target and how it is measured. Table only, until measures are built."""

    __tablename__ = "measures"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 200", name="name"),
        CheckConstraint("method IN ('script', 'derived', 'asked')", name="method"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    name: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    target: Mapped[Decimal | None] = mapped_column(Numeric)
    method: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class MeasureReading(Base):
    """One value of a measure. Table only."""

    __tablename__ = "measure_readings"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    measure_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("measures.id"), index=True)
    value: Mapped[Decimal] = mapped_column(Numeric)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ItemWindow(Base):
    """A weekly range an item may be planned in, overriding the windows it inherits (tech §3.6). Table only."""

    __tablename__ = "item_windows"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday"),
        CheckConstraint("starts < ends", name="range"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    weekday: Mapped[int] = mapped_column(SmallInteger)
    starts: Mapped[time] = mapped_column(Time)
    ends: Mapped[time] = mapped_column(Time)


class PlannedBlock(Base):
    """A planned slot of an item, timed or date only (table `blocks`). Planning (M5) writes them; `LinkBlocks` their events."""

    __tablename__ = "blocks"
    __table_args__ = (
        CheckConstraint("kind IN ('work', 'travel', 'joint')", name="kind"),
        CheckConstraint(
            "(on_date IS NULL AND starts_at < ends_at) OR (on_date IS NOT NULL AND starts_at IS NULL AND ends_at IS NULL)",
            name="when",
        ),
        CheckConstraint("(google_event_id IS NULL) = (google_calendar_id IS NULL)", name="event"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    kind: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    on_date: Mapped[date | None] = mapped_column(Date)
    # The event written for it, by Google's ids: they outlive the account's connection
    google_calendar_id: Mapped[str | None] = mapped_column(Text)
    google_event_id: Mapped[str | None] = mapped_column(Text)
    solver_run_id: Mapped[UUID | None] = mapped_column(Uuid)
