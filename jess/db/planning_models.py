"""
Planning's tables (tech §2.2): the items chosen for a week, planned blocks, item windows, measures and their readings.

`week_objectives` is written by `jess.commands.objectives`; the others are tables only, until their milestones.
"""

from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    Text,
    Time,
    Uuid,
    false,
    text,
)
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


class WeekObjective(Base):
    """
    An item chosen for a week (tech §3.5, D83), apart from its due date and its time box. Past weeks' rows stay.

    `week` is the week's first day in the user's formats when it was chosen: a Friday, Saturday, Sunday or Monday, the
    first days there are. The unique index takes those four as one week, so another format makes no second row.
    """

    __tablename__ = "week_objectives"
    __table_args__ = (
        CheckConstraint("week > '2001-01-01' AND EXTRACT(isodow FROM week) IN (1, 5, 6, 7)", name="week"),
        Index("uq_week_objectives_item_id_week", "item_id", text("((week - '2001-01-01'::date + 3) / 7)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    week: Mapped[date] = mapped_column(Date)
    # Not suggested for a later week, until it is chosen again
    dismissed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()
