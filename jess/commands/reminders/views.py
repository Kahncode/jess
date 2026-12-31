"""
A reminder as a command gives it, and as the app reads it, with what Jess says back (voice: Repeats and reminders).

"I'll remind you Thu 17/12 at 14:30.", "I'll remind you a day before it's due, at 09:00.", "I'll remind you when
Book the room is done, or Fri 18/12 at 09:00 at the latest."
"""

from datetime import datetime, time
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.specs import OnCondition
from jess.commands.conditions.watch_state import looks, read_watch_state
from jess.commands.conditions.words import WaitsFor, at_moment, moment, waiting
from jess.commands.items.common import Status
from jess.db.reminder_models import Condition, Reminder
from jess.db.time_models import Wake

# When a reminder before a due date comes, unless given: the time "Tomorrow" reminds you at too
MORNING = time(9)


class Kind(StrEnum):
    AT = "at"
    BEFORE_DUE = "before_due"
    CONDITION = "condition"


class _When(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class At(_When):
    """At a moment: "at 14:30"."""

    kind: Literal["at"] = "at"
    at: AwareDatetime


class BeforeDue(_When):
    """Some days before it's due, at a local time: "a day before it's due". Follows the open occurrence's date."""

    kind: Literal["before_due"] = "before_due"
    days_before: Annotated[int, Field(ge=0, le=365)] = 0
    at: time = MORNING


type ReminderWhen = Annotated[At | BeforeDue | OnCondition, Field(discriminator="kind")]


class ConditionView(BaseModel):
    id: UUID
    kind: str
    item_id: UUID | None
    status: Status | None
    at: datetime | None
    deadline: datetime | None
    fired_at: datetime | None
    fired_by: Literal["check", "deadline"] | None
    waits: WaitsFor


class ReminderView(BaseModel):
    id: UUID
    item_id: UUID
    kind: Kind
    at: datetime | None
    days_before: int | None
    time_of_day: time | None
    condition: ConditionView | None
    snoozed_until: datetime | None
    # When it comes next, None when it has nothing to come for, or is held (the item done, or Jess paused on it)
    next_at: datetime | None
    # Said back: "I'll remind you Thu 17/12 at 14:30."
    said: str
    created_at: datetime


def _days(days: int) -> str:
    if days == 0:
        return "on the day it's due"
    return {1: "a day", 7: "a week"}.get(days, f"{days} days") + " before it's due"


async def said_back(
    session: AsyncSession, reminder: Reminder, condition: Condition | None, waits: WaitsFor | None
) -> str:
    if reminder.snoozed_until is not None:
        return f"I'll remind you {await at_moment(session, reminder.snoozed_until)}."
    if reminder.kind == Kind.AT:
        assert reminder.at is not None  # noqa: S101 - the table's check
        return f"I'll remind you {await at_moment(session, reminder.at)}."
    if reminder.kind == Kind.BEFORE_DUE:
        assert reminder.days_before is not None  # noqa: S101
        assert reminder.time_of_day is not None  # noqa: S101
        return f"I'll remind you {_days(reminder.days_before)}, at {reminder.time_of_day:%H:%M}."
    assert condition is not None  # noqa: S101
    assert waits is not None  # noqa: S101
    latest = f", or {await moment(session, condition.deadline)} at the latest" if condition.deadline else ""
    line = f"I'll remind you when {waits.said}{latest}."
    if (watch := await read_watch_state(session, condition)) is not None and condition.fired_at is None:
        line += f" {looks(condition, watch)}"
    if waits.unread and condition.fired_at is None:
        line += " I can't read it right now, so I'm waiting."
    return line


def _condition_view(condition: Condition, waits: WaitsFor) -> ConditionView:
    columns = {name: getattr(condition, name) for name in ConditionView.model_fields if name != "waits"}
    return ConditionView(**columns, waits=waits)


async def _view(session: AsyncSession, reminder: Reminder, condition: Condition | None) -> ReminderView:
    next_at = (await session.execute(select(Wake.due_at).where(Wake.reminder_id == reminder.id))).scalar()
    waits = None if condition is None else await waiting(session, condition)
    return ReminderView(
        id=reminder.id,
        item_id=reminder.item_id,
        kind=Kind(reminder.kind),
        at=reminder.at,
        days_before=reminder.days_before,
        time_of_day=reminder.time_of_day,
        condition=None if condition is None or waits is None else _condition_view(condition, waits),
        snoozed_until=reminder.snoozed_until,
        next_at=next_at,
        said=await said_back(session, reminder, condition, waits),
        created_at=reminder.created_at,
    )


def _with_conditions() -> Select[Reminder, Condition]:
    query = select(Reminder, Condition).outerjoin(Condition, Condition.id == Reminder.condition_id)
    return query.execution_options(populate_existing=True)


async def reminder_view(session: AsyncSession, reminder_id: UUID) -> ReminderView | None:
    row = (await session.execute(_with_conditions().where(Reminder.id == reminder_id))).one_or_none()
    return None if row is None else await _view(session, *row)


async def item_reminders(session: AsyncSession, item_id: UUID) -> list[ReminderView]:
    """The item's reminders, the oldest first."""
    query = _with_conditions().where(Reminder.item_id == item_id).order_by(Reminder.created_at, Reminder.id)
    return [await _view(session, *row) for row in (await session.execute(query)).all()]
