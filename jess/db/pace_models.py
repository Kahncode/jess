"""How long things take and how much gets done (tech §3.8, §3.9): what was seen, and what is learned from it each night."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, Double, ForeignKey, Integer, SmallInteger, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

_MODE = "mode IN ('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')"
CHANGE_CHECKS = {
    "kind": "kind IN ('moved', 'longer', 'shorter', 'split')",
    "minutes": "minutes_before >= 0 AND minutes_after >= 0",
}
FINISHED_CHECKS = {
    "mode": _MODE,
    "took": "took IN ('quicker', 'about_right', 'longer')",
    "minutes": "said_min >= 1 AND planned_min >= 0 AND spent_min BETWEEN 0 AND planned_min",
}
DAY_CHECKS = {
    "mode": _MODE,
    "what": "what IN ('done', 'slipped', 'event', 'meetings', 'off')",
    "item": "(what IN ('meetings', 'off')) = (item_id IS NULL)",
    "minutes": "minutes >= 0 AND said_min >= 0",
    "when": "(starts_at IS NULL) = (ends_at IS NULL) AND starts_at < ends_at",
}
RATIO_CHECKS = {
    "mode": _MODE,
    "of": (
        "(of = 'everything' AND mode IS NULL AND project_id IS NULL)"
        " OR (of = 'mode' AND mode IS NOT NULL AND project_id IS NULL) OR (of = 'project' AND project_id IS NOT NULL)"
    ),
    "ratio": "ratio > 0 AND ratio < 'Infinity' AND spread >= 0 AND spread < 'Infinity' AND tasks >= 0",
}
CAPACITY_CHECKS = {
    "mode": _MODE,
    "of": "num_nonnulls(weekday, mode, window_id) = CASE of WHEN 'day' THEN 0 ELSE 1 END",
    "which": (
        "of = 'day' OR (of = 'weekday' AND weekday BETWEEN 0 AND 6) OR (of = 'mode' AND mode IS NOT NULL)"
        " OR (of = 'window' AND window_id IS NOT NULL)"
    ),
    "minutes": "minutes >= 0 AND days >= 0",
}


def _checks(checks: dict[str, str]) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(check, name=name) for name, check in checks.items())


def _item_id(*, nullable: bool = False) -> Mapped[UUID]:
    return mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"), index=True, nullable=nullable)


class BlockChange(Base):
    """A planned time you changed, in Jess or in Google. Written by the command that changes the block, and undone with it."""

    __tablename__ = "block_changes"
    __table_args__ = _checks(CHANGE_CHECKS)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    block_id: Mapped[UUID] = mapped_column(Uuid)
    # `split`: less time in one go, for a task whose rest goes elsewhere
    kind: Mapped[str] = mapped_column(Text)
    minutes_before: Mapped[int] = mapped_column(Integer)
    minutes_after: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FinishedTask(Base):
    """What happened to a task by the time it was done, or to one occurrence of it."""

    __tablename__ = "finished_tasks"
    __table_args__ = _checks(FINISHED_CHECKS)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # The day it was worked on last, where you were
    day: Mapped[date] = mapped_column(Date)
    mode: Mapped[str | None] = mapped_column(Text)
    # The nearest one above it, which may be gone since
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    # Its estimate, as said
    said_min: Mapped[int | None] = mapped_column(Integer)
    # The planned time it had, but for the times it slipped; and how much of it was over when it was done
    planned_min: Mapped[int] = mapped_column(Integer)
    spent_min: Mapped[int] = mapped_column(Integer)
    # What you said in the evening wrap
    took: Mapped[str | None] = mapped_column(Text)
    # How often you changed its blocks
    moved: Mapped[int] = mapped_column(Integer)
    resized: Mapped[int] = mapped_column(Integer)
    split: Mapped[int] = mapped_column(Integer)
    # Its planned times that passed without it, and those an event took the place of
    slipped: Mapped[int] = mapped_column(Integer)
    event_there: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_column()


class DayTime(Base):
    """What a past day's time went to, or was planned for: one row a planned time or a task done without one, one for all its meetings."""

    __tablename__ = "day_times"
    __table_args__ = _checks(DAY_CHECKS)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    day: Mapped[date] = mapped_column(Date, index=True)
    # `event`: it slipped, and an event had taken its place. `meetings`: the day is known, even with none. `off`: a day a
    # space was off, which nothing is learned from
    what: Mapped[str] = mapped_column(Text)
    item_id: Mapped[UUID | None] = _item_id(nullable=True)
    mode: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    minutes: Mapped[int] = mapped_column(Integer)
    # This time's share of the finished task's estimate. None: its own length is what counts
    said_min: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_column()


class LearnedRatio(Base):
    """How long things take against what was said. Written anew each night."""

    __tablename__ = "learned_ratios"
    __table_args__ = _checks(RATIO_CHECKS)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # A project has one for each mode of its tasks
    of: Mapped[str] = mapped_column(Text)
    mode: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    ratio: Mapped[float] = mapped_column(Double)
    # How far apart the tasks were, on the same scale as the ratio's logarithm
    spread: Mapped[float] = mapped_column(Double)
    # How many tasks it rests on
    tasks: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_column()


class LearnedCapacity(Base):
    """How much gets done in a day, as the daily limit counts it. Written anew each night."""

    __tablename__ = "learned_capacities"
    __table_args__ = _checks(CAPACITY_CHECKS)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    of: Mapped[str] = mapped_column(Text)
    # 0 is Monday
    weekday: Mapped[int | None] = mapped_column(SmallInteger)
    mode: Mapped[str | None] = mapped_column(Text)
    window_id: Mapped[UUID | None] = mapped_column(Uuid)
    minutes: Mapped[int] = mapped_column(Integer)
    # How many days it rests on
    days: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_column()
