"""
Conditions and reminders (tech §3.3, §3.4; features §3, §8).

- `conditions`: a check registered in code (`jess.commands.conditions`), with what it checks and an optional deadline.
  It fires once, on itself or its deadline, whichever comes first. While it hasn't, it is a wake of the time engine
  (`wakes.condition_id`), kept by a database trigger, undo included. Written by commands.
- `condition_states`: each condition's small saved state, the last thing its check saw, so a change is decided in
  code. The engine's own, written on every check, so the command layer doesn't record it.
- `reminders`: a reminder on an item, at a time, a number of days before it's due, or when a condition fires. Its
  wake (`wakes.reminder_id`) is kept by database triggers from the reminder, its item, the item's open occurrence and
  the time zone you are in, trips included, so every command and every undo moves it: none while the item is done, dropped, or Jess is
  paused on it (`jess_paused`), which holds it until it is back.
"""

from datetime import datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    Time,
    Uuid,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column
from jess.db.item_models import STATUSES

CONDITION_KINDS = "('items.status', 'time.passed', 'events.ended', 'events.changed', 'mail.replied', 'watch.script')"
CONDITION_CHECKS = {
    "kind": f"kind IN {CONDITION_KINDS}",
    "what": (
        "CASE kind WHEN 'items.status' THEN item_id IS NOT NULL AND at IS NULL"
        " WHEN 'time.passed' THEN item_id IS NULL AND status IS NULL AND at IS NOT NULL"
        " ELSE item_id IS NULL AND status IS NULL AND at IS NULL END"
    ),
    "event": (
        "CASE WHEN kind IN ('events.ended', 'events.changed')"
        " THEN account_id IS NOT NULL AND calendar_id IS NOT NULL AND event_id IS NOT NULL"
        " AND thread_id IS NULL"
        " WHEN kind = 'mail.replied'"
        " THEN account_id IS NOT NULL AND thread_id IS NOT NULL AND calendar_id IS NULL AND event_id IS NULL"
        " ELSE account_id IS NULL AND calendar_id IS NULL AND event_id IS NULL AND thread_id IS NULL END"
    ),
    "watch": (
        "CASE kind WHEN 'watch.script' THEN says IS NOT NULL AND script IS NOT NULL AND every_min BETWEEN 15 AND 10080"
        " AND (page IS NULL) <> (tool_id IS NULL) AND (tool_id IS NULL) = (arguments IS NULL)"
        " ELSE says IS NULL AND script IS NULL AND every_min IS NULL"
        " AND page IS NULL AND tool_id IS NULL AND arguments IS NULL END"
    ),
    "status": f"status IN {STATUSES}",
    "fired": "(fired_at IS NULL) = (fired_by IS NULL) AND (fired_at IS NULL) = (fired_for IS NULL)",
    "fired_by": "fired_by IN ('check', 'deadline') AND (fired_by <> 'deadline' OR deadline IS NOT NULL)",
    "paused": "paused OR paused_until IS NULL",
}
STATE_LENGTH = 4096
REMINDER_CHECKS = {
    "kind": "kind IN ('at', 'before_due', 'condition')",
    "when": (
        "CASE kind"
        " WHEN 'at' THEN at IS NOT NULL AND days_before IS NULL AND time_of_day IS NULL AND condition_id IS NULL"
        " WHEN 'before_due' THEN at IS NULL AND days_before IS NOT NULL AND time_of_day IS NOT NULL"
        " AND condition_id IS NULL"
        " ELSE at IS NULL AND days_before IS NULL AND time_of_day IS NULL AND condition_id IS NOT NULL END"
    ),
    "days_before": "days_before BETWEEN 0 AND 365",
}


class Condition(Base):
    """
    A condition: its check (`kind`), what the check reads, and its deadline. Fired once: when, by what, and for when.

    `fired_for` is the moment it came true for: when its check saw it, or its deadline.
    """

    __tablename__ = "conditions"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in CONDITION_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    # items.status: the item it watches, and the status it waits for; none: any change
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    status: Mapped[str | None] = mapped_column(Text)
    # time.passed: the moment
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # events.ended and events.changed: the event, by the provider's ids, so it is found again once its account, removed
    # meanwhile, is back
    account_id: Mapped[str | None] = mapped_column(Text)
    calendar_id: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[str | None] = mapped_column(Text)
    # mail.replied: the thread, of the account above, by the provider's id
    thread_id: Mapped[str | None] = mapped_column(Text)
    # watch.script: what it waits for, after "when"; the script of the library that tells; and what it is given: a page of
    # the web, or the answer of a tool that reads, of a service the user connected (its id, as the tool may go)
    says: Mapped[str | None] = mapped_column(Text)
    script: Mapped[str | None] = mapped_column(Text)
    page: Mapped[str | None] = mapped_column(Text)
    tool_id: Mapped[UUID | None] = mapped_column(Uuid)
    arguments: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # And how often it looks, in minutes
    every_min: Mapped[int | None] = mapped_column(Integer)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fired_by: Mapped[str | None] = mapped_column(Text)
    fired_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Not checked until that moment, or until resumed when `paused_until` is None
    paused: Mapped[bool] = mapped_column(Boolean, server_default=false())
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class ConditionState(Base):
    """A condition's saved state: what its check saw last, a few KB at most."""

    __tablename__ = "condition_states"
    __table_args__ = (CheckConstraint(f"length(state) <= {STATE_LENGTH}", name="state"),)

    condition_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("conditions.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    state: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The last run that looked, for a check that needs one
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))


class Reminder(Base):
    """
    A reminder on an item: at a time, some days before it's due at a local time, or when a condition fires.

    `last_for` is the moment it last arrived for, and `occurrence_id` the open occurrence it was for (a plain
    reference: an occurrence may go), which Done finishes. `snoozed_until` is set by In an hour and Tomorrow, and
    cleared when it arrives again. `late_until` is set when it last arrived late: Jess was offline until then.
    """

    __tablename__ = "reminders"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in REMINDER_CHECKS.items()),
        Index("uq_reminders_condition_id", "condition_id", unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    kind: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Before it's due: so many days before, at this local time, where you are (or in a fixed series' zone)
    days_before: Mapped[int | None] = mapped_column(SmallInteger)
    time_of_day: Mapped[time | None] = mapped_column(Time)
    condition_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("conditions.id"))
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # For one before an item's due date, that moment on your clock: a trip that moves it never brings it again
    last_local: Mapped[datetime | None] = mapped_column(DateTime)
    occurrence_id: Mapped[UUID | None] = mapped_column(Uuid)
    late_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
