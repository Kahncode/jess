"""
A reminder's card in the Inbox (features §3; voice: Repeats and reminders): its item's name, why now, and options.

Its options are Done, In an hour and Tomorrow:

- Done finishes the item, or, on a repeating one, the occurrence it came for, and only that one.
- In an hour and Tomorrow (at 09:00, in the home zone) set it again; when it comes then, it is the same reminder.

Beside it in the Inbox: its task, when you set the reminder, and when it came late, until when Jess was offline.
"""

from datetime import timedelta
from typing import Any, Literal, Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.words import at_moment, zone
from jess.commands.decisions.beside import Beside, ReminderBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.items.common import ItemView, Preset, Status, get_item, view
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Command, Done
from jess.commands.reminders.commands import KIND
from jess.commands.reminders.examples import example_at
from jess.commands.reminders.rows import get_reminder
from jess.commands.reminders.views import MORNING, ReminderView, reminder_view
from jess.commands.series import clock
from jess.commands.series.engine import OccurrenceStatus, finish
from jess.commands.series.rules import comes_at
from jess.db.models import Item
from jess.db.reminder_models import Reminder
from jess.db.series_models import Occurrence

DONE = "done"
IN_AN_HOUR = "in_an_hour"
TOMORROW = "tomorrow"
_TITLE_LENGTH = 120
type Later = Literal["in_an_hour", "tomorrow"]


def payload(title: str, line: str) -> ChoosePayload:
    options = [
        Option(key=DONE, label="Done"),
        Option(key=IN_AN_HOUR, label="In an hour"),
        Option(key=TOMORROW, label="Tomorrow"),
    ]
    return ChoosePayload(title=title[:_TITLE_LENGTH], line=line.replace("<", "&lt;"), options=options)


class FinishReminded(Command[ItemView]):
    """Done on a reminder's card: the item is finished, or the occurrence the reminder came for, only that one."""

    command = "reminders.done"
    reminder_id: UUID
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id)
        query = select(Reminder.occurrence_id).where(Reminder.id == self.reminder_id)
        occurrence_id = (await session.execute(query)).scalar_one_or_none()
        if occurrence_id is not None:
            query = select(Occurrence).where(Occurrence.id == occurrence_id).with_for_update()
            occurrence = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
            if occurrence is not None and occurrence.status == OccurrenceStatus.OPEN:
                await finish(session, occurrence)
        elif item.status not in {Status.DONE, Status.DROPPED}:
            await Complete(item_id=item.id).apply(session)
        return Done(f"Done: {item.title}", view(await get_item(session, item.id)), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        reminder = await example_at(session)
        return cls(reminder_id=reminder.id, item_id=reminder.item_id)


class SnoozeReminder(Command[ReminderView]):
    """In an hour, or Tomorrow at 09:00: the reminder comes again then."""

    command = "reminders.snooze"
    reminder_id: UUID
    until: Later

    async def apply(self, session: AsyncSession) -> Done[ReminderView]:
        reminder = await get_reminder(session, self.reminder_id, lock=True)
        item = await get_item(session, reminder.item_id)
        now = clock.now()
        if self.until == IN_AN_HOUR:
            at = now.replace(second=0, microsecond=0) + timedelta(hours=1)
        else:
            home = await zone(session)
            at = comes_at(now.astimezone(home).date() + timedelta(days=1), MORNING, home)
        await session.execute(update(Reminder).where(Reminder.id == reminder.id).values(snoozed_until=at))
        snoozed = await reminder_view(session, reminder.id)
        assert snoozed is not None  # noqa: S101 - updated above
        return Done(f"I'll remind you {await at_moment(session, at)}", snoozed, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(reminder_id=(await example_at(session)).id, until=TOMORROW)


async def _project(session: AsyncSession, parent_id: UUID | None) -> str | None:
    """The title of the project the item is in, the nearest one up its parents; None: on its own."""
    seen: set[UUID] = set()
    while parent_id is not None and parent_id not in seen:
        seen.add(parent_id)
        row = (
            await session.execute(select(Item.title, Item.preset, Item.parent_id).where(Item.id == parent_id))
        ).first()
        if row is None:
            return None
        if row.preset == Preset.PROJECT:
            return row.title
        parent_id = row.parent_id
    return None


def _reminder_id(card: DecisionView) -> UUID:
    return UUID(card.matter_key.removeprefix(f"{KIND}:"))


class ReminderCard(DecisionKind):
    name = KIND
    template = Template.CHOOSE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer) or card.item_id is None:
            return None
        reminder_id = _reminder_id(card)
        if answer.option == DONE:
            return FinishReminded(reminder_id=reminder_id, item_id=card.item_id)
        later: Later = IN_AN_HOUR if answer.option == IN_AN_HOUR else TOMORROW
        return SnoozeReminder(reminder_id=reminder_id, until=later)

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        reminder = await session.get(Reminder, _reminder_id(card))
        item = None if reminder is None else await session.get(Item, reminder.item_id)
        if reminder is None or item is None or card.decide_by is None:
            return None
        return ReminderBeside(
            item_id=item.id,
            project=await _project(session, item.parent_id),
            estimate_min=item.estimate_min,
            set_at=reminder.created_at,
            due_at=card.decide_by,
            late_until=reminder.late_until,
        )


register_kind(ReminderCard())
