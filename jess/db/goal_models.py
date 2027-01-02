"""
The number of a goal (tech §2.2, D204): how it is measured, what was read of it, and what reads it by itself.

`measures` and `measure_readings` are written by `jess.commands.goals`. The other two are the engine's: where the script
of a measure is, and the goals Jess has thought of a measure for.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, Text, Uuid, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

MEASURE_CHECKS = {
    "name": "name = btrim(name) AND length(name) BETWEEN 1 AND 200",
    "unit": "unit = btrim(unit) AND length(unit) BETWEEN 1 AND 40",
    "method": "method IN ('script', 'derived', 'asked')",
    "target": "target <> 'NaN' AND start <> 'NaN' AND start <> target",
    "asked_every": (
        "(method = 'asked') = (asked_every IS NOT NULL) AND asked_every IN ('weekly', 'monthly', 'quarterly', 'yearly')"
    ),
    "script": (
        "CASE method WHEN 'script' THEN every_min IS NOT NULL AND every_min BETWEEN 15 AND 10080"
        " AND (page IS NULL) <> (tool_id IS NULL) AND (tool_id IS NULL) = (arguments IS NULL)"
        " ELSE every_min IS NULL AND page IS NULL AND tool_id IS NULL AND arguments IS NULL END"
    ),
}


class Measure(Base):
    """How one item is measured, and what to reach. A goal without one is measured by the work done on it."""

    __tablename__ = "measures"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in MEASURE_CHECKS.items()),
        Index("uq_measures_item_id", "item_id", unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    name: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    # Where it was at the start. None: its first reading is the start
    start: Mapped[Decimal | None] = mapped_column(Numeric)
    target: Mapped[Decimal] = mapped_column(Numeric)
    method: Mapped[str] = mapped_column(Text)
    asked_every: Mapped[str | None] = mapped_column(Text)
    # Of a script: the page it reads, or the tool of a connected service with what it is given, and how often
    page: Mapped[str | None] = mapped_column(Text)
    tool_id: Mapped[UUID | None] = mapped_column(Uuid)
    arguments: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    every_min: Mapped[int | None] = mapped_column(Integer)
    # Its words may be someone else's
    tainted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class MeasureReading(Base):
    """One value of a measure, and where it comes from: you, or its script. It goes with its measure."""

    __tablename__ = "measure_readings"
    __table_args__ = (
        CheckConstraint("source IN ('you', 'script')", name="source"),
        CheckConstraint("value <> 'NaN'", name="value"),
        Index("ix_measure_readings_measure_id_read_at", "measure_id", "read_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    measure_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("measures.id", ondelete="CASCADE"))
    value: Mapped[Decimal] = mapped_column(Numeric)
    source: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MeasureLook(Base):
    """What reads a measure by its script: the script, how the last look went, and when the next one is."""

    __tablename__ = "measure_looks"

    measure_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("measures.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # A digest of what it reads and how it is called: of another, it starts again
    made_for: Mapped[str] = mapped_column(Text)
    # Of the library. None: still to be written
    script: Mapped[str | None] = mapped_column(Text)
    # `jess.commands.conditions.watch_state.WatchState`, as a watch keeps
    state: Mapped[str] = mapped_column(Text)
    # None: it looks no more, as nothing there says the number
    next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The last look that read a number, the same as before included
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why the last one read none
    why: Mapped[str | None] = mapped_column(Text)


class MeasureProposal(Base):
    """A goal Jess thought of a measure for, once, and the run that did."""

    __tablename__ = "measure_proposals"

    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    tries: Mapped[int] = mapped_column(Integer, server_default="1")
