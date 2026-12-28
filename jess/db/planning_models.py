"""
Planning's tables (tech §2.2): the items chosen for a week, planned blocks, travel, measures and their readings.

`week_objectives` is written by `jess.commands.objectives`, `blocks` and the two tables of your choices about a plan by
`jess.commands.planning`, `travel_blocks` by `jess.commands.travel`; the measures are tables only, until their
milestone. `plan_runs` is history: each replan, with its result.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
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


class PlannedBlock(Base):
    """A planned slot of an item, timed or date only (table `blocks`). `jess.commands.planning` writes them."""

    __tablename__ = "blocks"
    __table_args__ = (
        CheckConstraint("kind IN ('work', 'joint')", name="kind"),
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
    # The run of `plan_runs` that last placed it; None when it was placed between two replans
    solver_run_id: Mapped[UUID | None] = mapped_column(Uuid)
    # You moved it, in Jess or in Google: a replan leaves it there (D84)
    pinned: Mapped[bool] = mapped_column(Boolean, server_default=false())


TRAVEL_CHECKS = {
    "way": "way IN ('there', 'back')",
    "for": "(calendar_id IS NULL) = (event_id IS NULL) AND (event_id IS NULL) <> (block_id IS NULL)",
    "when": "(starts_at IS NULL) = (ends_at IS NULL) AND starts_at < ends_at AND (starts_at IS NULL OR why IS NULL)",
    "modes": " AND ".join(
        f"{name} IN ('bike', 'transit', 'driving', 'walking', 'taxi')" for name in ("mode", "instead_of", "asked_mode")
    ),
    "event": (
        "(google_event_id IS NULL) = (google_calendar_id IS NULL) AND (google_event_id IS NULL) = (account_id IS NULL)"
        " AND (google_event_id IS NULL OR starts_at IS NOT NULL)"
    ),
}


class TravelBlock(Base):
    """
    The way to something with a place, or back from it (tech §3.7, D92): when, or why there is no time for it.

    For an event of yours, by the provider's ids, or a planned block, by its own, which may be gone since. No time that
    Google Maps gave is here (D89): only when the block in your calendar is.
    """

    __tablename__ = "travel_blocks"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in TRAVEL_CHECKS.items()),
        Index("uq_travel_blocks_event", "user_id", "calendar_id", "event_id", "way", unique=True),
        Index("uq_travel_blocks_block", "user_id", "block_id", "way", unique=True),
        Index("ix_travel_blocks_at", "at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    way: Mapped[str] = mapped_column(Text)
    calendar_id: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[str | None] = mapped_column(Text)
    block_id: Mapped[UUID | None] = mapped_column(Uuid)
    # When you must be there, or may leave
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The addresses, which may be someone else's words. None: home, or nothing to go from
    origin: Mapped[str | None] = mapped_column(Text)
    destination: Mapped[str | None] = mapped_column(Text)
    # For a place from Google Maps, whose words above are yours: its row of `places`, which may be gone since
    origin_place_id: Mapped[UUID | None] = mapped_column(Uuid)
    destination_place_id: Mapped[UUID | None] = mapped_column(Uuid)
    # A digest of all it was worked out from: once that is another, it is worked out again
    made_from: Mapped[str] = mapped_column(Text)
    mode: Mapped[str | None] = mapped_column(Text)
    # Why this mode, by your rules (`jess.commands.travel.choosing.ModeReason`), and the one it stands in for
    reason: Mapped[str | None] = mapped_column(Text)
    instead_of: Mapped[str | None] = mapped_column(Text)
    # The mode you asked for, for this trip alone
    asked_mode: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why it has no time (`jess.commands.travel.times.WhyUnknown`)
    why: Mapped[str | None] = mapped_column(Text)
    in_time: Mapped[bool] = mapped_column(Boolean)
    # The event written for it, and the provider's id of its account
    account_id: Mapped[str | None] = mapped_column(Text)
    google_calendar_id: Mapped[str | None] = mapped_column(Text)
    google_event_id: Mapped[str | None] = mapped_column(Text)
    # You moved or deleted it in Google: it stays as you left it
    yours: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class PlanException(Base):
    """Your yes to one exception: this rule doesn't hold for this task until then. The rule may be gone since."""

    __tablename__ = "plan_exceptions"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    rule_id: Mapped[UUID] = mapped_column(Uuid)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class AvoidedTime(Base):
    """Where a block of the item was that you deleted in Google: it isn't planned there again."""

    __tablename__ = "avoided_times"
    __table_args__ = (CheckConstraint("starts_at < ends_at", name="when"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class PlanRun(Base):
    """
    One run of the planner: a replan, one exception you allowed, or a plan shown first, with what it did or why not.

    One at a time: the unique index. `place_at` is the time an exception was offered for. A preview that `keeps` another
    writes it as it was shown, and is a replan from then on.
    """

    __tablename__ = "plan_runs"
    __table_args__ = (
        CheckConstraint("kind IN ('replan', 'exception', 'preview')", name="kind"),
        CheckConstraint(
            "(kind = 'exception') = (item_id IS NOT NULL) AND (item_id IS NULL) = (rule_id IS NULL)"
            " AND (item_id IS NULL) = (place_at IS NULL)",
            name="exception",
        ),
        CheckConstraint("status IN ('running', 'planned', 'refused', 'interrupted')", name="status"),
        CheckConstraint(
            "(status = 'planned') = (result IS NOT NULL) AND (status = 'refused') = (refusal IS NOT NULL)"
            " AND (status = 'running') = (finished_at IS NULL)",
            name="ended",
        ),
        CheckConstraint("(draft IS NOT NULL) = (kind = 'preview' AND status = 'planned')", name="draft"),
        CheckConstraint("keeps IS NULL OR kind <> 'exception'", name="keeps"),
        Index("uq_plan_runs_running", "user_id", unique=True, postgresql_where=text("status = 'running'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    item_id: Mapped[UUID | None] = mapped_column(Uuid)
    rule_id: Mapped[UUID | None] = mapped_column(Uuid)
    place_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The plan shown that you said yes to
    keeps: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("plan_runs.id"))
    status: Mapped[str] = mapped_column(Text)
    # The week it was asked for, by its first day, as the weekly review does: every week up to it is planned from then on.
    # None: the weeks your settings say
    week: Mapped[date | None] = mapped_column(Date)
    # The queue's job that runs it (`procrastinate_jobs`)
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    # The agent run that asked for it and carries it out, in its lease; None for one of yours
    asked_by_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # What it wrote, undone as one; None when nothing changed
    change_set_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("change_sets.id"))
    # `jess.commands.planning.result`
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    refusal: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # A plan shown, as it is to be written (`jess.commands.planning.draft`)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class NewTask(Base):
    """
    An item the planner hasn't looked at yet: it takes free time by itself once it is ready to plan (features §7).

    It leaves with the first plan that knows its length, or once it was looked at by itself, whatever came of it.
    """

    __tablename__ = "new_tasks"

    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    created_at: Mapped[datetime] = created_at_column()


class SeenConflict(Base):
    """
    A block on something else in your calendar that Jess dealt with, once: moved, asked about or told.

    `key` is the block and both times, so undoing a move doesn't have it made again.
    """

    __tablename__ = "seen_conflicts"
    __table_args__ = (Index("uq_seen_conflicts_user_id_key", "user_id", "key", unique=True),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    key: Mapped[str] = mapped_column(Text)
    # When the block is over: it says nothing any more
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WeekObjective(Base):
    """
    An item chosen for a week (tech §3.5, D83), apart from its due date and its time box. Past weeks' rows stay.

    `week` is the week's first day in the user's formats when it was chosen: a Friday, Saturday, Sunday or Monday, the
    first days there are. The unique index takes those four as one week, so another format makes no second row.
    """

    __tablename__ = "week_objectives"
    __table_args__ = (
        CheckConstraint("said IN ('done', 'partly_done', 'not_touched')", name="said"),
        CheckConstraint("week > '2001-01-01' AND EXTRACT(isodow FROM week) IN (1, 5, 6, 7)", name="week"),
        Index("uq_week_objectives_item_id_week", "item_id", text("((week - '2001-01-01'::date + 3) / 7)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    week: Mapped[date] = mapped_column(Date)
    # Not suggested for a later week, until it is chosen again
    dismissed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # What you say came of it, in the weekly review. None: what Jess found
    said: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
