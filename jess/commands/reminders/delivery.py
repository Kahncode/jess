"""
A reminder arriving (features §3, §8; tech §3.4, D57): its wake is claimed once, and its job raises its card.

A reminder has no late limit: one due while Jess was offline arrives once it is back, and says the time it was for and
that Jess was offline. That is when its wake was claimed long after it was due, or, on a condition, when the condition
fired long after its deadline. One whose moment was set in the past comes at once, and isn't late.
"""

from datetime import datetime, timedelta
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.words import came_true, moment
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.views import DecisionView
from jess.commands.items.common import Status, quoted
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.reminders.card import payload
from jess.commands.reminders.commands import KIND, matter_key
from jess.commands.reminders.examples import example_at
from jess.commands.series.engine import oldest_open
from jess.db.models import Item
from jess.db.reminder_models import Condition, Reminder
from jess.db.time_models import Wake
from jess.jobs import defer, job

# Later than this after its time, a reminder says Jess was offline: the loop claims a due wake within a second
LATE_AFTER = timedelta(minutes=5)


async def _why(session: AsyncSession, reminder: Reminder, condition: Condition | None, at: datetime) -> str:
    from jess.commands.people.in_touch import why_now  # noqa: PLC0415 - it makes reminders

    if reminder.snoozed_until is None and (said := await why_now(session, reminder.item_id)) is not None:
        return said
    if condition is not None and reminder.snoozed_until is None:
        return await came_true(session, condition)
    return f"You asked for {await moment(session, at)}."


def _offline_until(
    reminder: Reminder, due_at: datetime, claimed_at: datetime, condition: Condition | None
) -> datetime | None:
    if claimed_at - due_at > LATE_AFTER:
        return claimed_at
    # A snoozed reminder is for its new time, never for its condition's firing, as in `_why`
    if condition is not None and reminder.snoozed_until is None and condition.fired_at and condition.fired_for:
        return condition.fired_at if condition.fired_at - condition.fired_for > LATE_AFTER else None
    return None


class DeliverReminder(Command[DecisionView | None]):
    """A reminder's time came: its card, in the Inbox. Its value: the card, None when it has nothing to come for."""

    command = "reminders.deliver"
    reminder_id: UUID
    # When its wake was due, and when it was claimed
    due_at: AwareDatetime
    claimed_at: AwareDatetime

    async def apply(self, session: AsyncSession) -> Done[DecisionView | None]:
        # The item first, as its own changes lock it before their trigger reaches its reminders. Locked, so one finished
        # or dropped at this moment either ends it first, or sees its card and closes it
        reminded = select(Item).join(Reminder, Reminder.item_id == Item.id).where(Reminder.id == self.reminder_id)
        reminded = reminded.with_for_update(of=Item).execution_options(populate_existing=True)
        item = (await session.execute(reminded)).scalar_one_or_none()
        query = select(Reminder).where(Reminder.id == self.reminder_id).with_for_update()
        reminder = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
        if item is None or reminder is None:
            return Done("Nothing to remind you of", None)
        at = (await session.execute(text("SELECT jess_reminder_moment(:id)"), {"id": reminder.id})).scalar_one()
        held = item.status in {Status.DONE, Status.DROPPED} or item.jess_paused
        if held or at is None or at > self.claimed_at:
            return Done("Nothing to remind you of", None)
        condition = None if reminder.condition_id is None else await session.get(Condition, reminder.condition_id)
        line = await _why(session, reminder, condition, at)
        if (offline := _offline_until(reminder, self.due_at, self.claimed_at, condition)) is not None:
            line += f" I was offline until {await moment(session, offline)}."
        values: dict[str, object] = {"late_until": offline}
        raised = RaiseDecision(
            kind=KIND,
            matter_key=matter_key(reminder.id),
            material=at.isoformat(),
            payload=payload(item.title, line),
            item_id=item.id,
            decide_by=at,
        )
        card = (await raised.apply(session)).value
        if reminder.snoozed_until is not None:
            values["snoozed_until"] = None
        else:
            occurrence = await oldest_open(session, item.id)
            values |= {"last_for": at, "occurrence_id": None if occurrence is None else occurrence.id}
            values["last_local"] = _local(reminder, item)
        await session.execute(update(Reminder).where(Reminder.id == reminder.id).values(**values))
        return Done(f"Reminded you of {quoted(item.title)}", card, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        reminder = await example_at(session)
        assert reminder.at is not None  # noqa: S101 - at a time
        return cls(reminder_id=reminder.id, due_at=reminder.at, claimed_at=reminder.at + timedelta(minutes=1))


def _local(reminder: Reminder, item: Item) -> datetime | None:
    """The time it came for on your clock, for one before the item's due date: a trip may move its moment."""
    if item.due is None or reminder.days_before is None or reminder.time_of_day is None:
        return None
    return datetime.combine(item.due - timedelta(days=reminder.days_before), reminder.time_of_day)


async def claim_reminders(session: AsyncSession, now: datetime, limit: int) -> int:
    """Claim the reminders due: each queues the job that delivers it, and its wake goes. Return how many."""
    statement = (
        select(Wake.id, Wake.reminder_id, Wake.due_at)
        .where(Wake.kind == "reminder", Wake.run_id.is_(None), Wake.due_at <= now)
        .order_by(Wake.due_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    due = (await session.execute(statement)).all()
    for _, reminder_id, due_at in due:
        arguments = {"due_at": due_at.isoformat(), "claimed_at": now.isoformat()}
        await defer(session, reminder_came, reminder_id=str(reminder_id), **arguments)
    if due:
        await session.execute(delete(Wake).where(Wake.id.in_([wake_id for wake_id, _, _ in due])))
    return len(due)


@job(name="reminders.came")
async def reminder_came(session: AsyncSession, reminder_id: str, due_at: str, claimed_at: str) -> None:
    """A reminder's wake was claimed: deliver it, once."""
    command = DeliverReminder(
        reminder_id=UUID(reminder_id),
        due_at=datetime.fromisoformat(due_at),
        claimed_at=datetime.fromisoformat(claimed_at),
    )
    await execute(session, command, actor=Actor.JESS)
