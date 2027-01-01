"""
Adding, changing and removing a reminder (features §3), each one change set with undo.

Its wake follows from the rows the database keeps it from (`jess.db.reminder_models`), so the commands write none.
Removing one dismisses its card still open.
"""

from datetime import timedelta
from typing import Self
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.setting import remove_condition
from jess.commands.conditions.watch_state import broken_matter
from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.commands.items.common import get_item, quoted
from jess.commands.layer import Command, Done
from jess.commands.reminders.rows import add_reminder, change_reminder, get_reminder, remindable
from jess.commands.reminders.views import At, ReminderView, ReminderWhen, reminder_view
from jess.commands.series import clock
from jess.db.models import Decision
from jess.db.reminder_models import Reminder

KIND = "reminders.due"


def matter_key(reminder_id: UUID) -> str:
    """The matter of a reminder's card: one card per reminder, raised again each time it comes."""
    return f"{KIND}:{reminder_id}"


async def _view(session: AsyncSession, reminder_id: UUID) -> ReminderView:
    view = await reminder_view(session, reminder_id)
    assert view is not None  # noqa: S101 - written in this command
    return view


class AddReminder(Command[ReminderView]):
    """Remind you of an item: at a time, some days before it's due, or when a condition fires, by its deadline."""

    command = "reminders.add"
    item_id: UUID
    when: ReminderWhen

    async def apply(self, session: AsyncSession) -> Done[ReminderView]:
        item = await remindable(session, self.item_id)
        view = await _view(session, await add_reminder(session, item, self.when))
        return Done(view.said, view, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reminders.examples import example_condition  # noqa: PLC0415 - examples run this

        return cls.model_validate((await example_condition(session)).model_dump())


class ChangeReminder(Command[ReminderView]):
    """Change when a reminder comes. It comes again as a new one, even if it came already."""

    command = "reminders.change"
    reminder_id: UUID
    when: ReminderWhen

    async def apply(self, session: AsyncSession) -> Done[ReminderView]:
        reminder = await get_reminder(session, self.reminder_id, lock=True)
        item = await remindable(session, reminder.item_id)
        await change_reminder(session, reminder, item, self.when)
        view = await _view(session, reminder.id)
        return Done(view.said, view, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reminders.examples import example_on_condition  # noqa: PLC0415

        at = clock.now().replace(microsecond=0) + timedelta(hours=2)
        return cls(reminder_id=(await example_on_condition(session)).id, when=At(at=at))


class RemoveReminder(Command[ReminderView]):
    """Remove a reminder, with its condition. Its card still open is dismissed. Its value: the reminder as it was."""

    command = "reminders.remove"
    reminder_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ReminderView]:
        reminder = await get_reminder(session, self.reminder_id, lock=True)
        item = await get_item(session, reminder.item_id)
        view = await _view(session, reminder.id)
        keys = [matter_key(reminder.id), broken_matter(reminder.condition_id)]
        cards = select(Decision).where(Decision.matter_key.in_(keys), Decision.state == "open")
        for card in (await session.execute(cards.with_for_update())).scalars():
            await close(session, card, DecisionState.DISMISSED, None)
        await session.execute(delete(Reminder).where(Reminder.id == reminder.id))
        if reminder.condition_id is not None:
            await remove_condition(session, reminder.condition_id)
        return Done(f"Removed the reminder on {quoted(item.title)}", view, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reminders.examples import example_on_condition  # noqa: PLC0415

        return cls(reminder_id=(await example_on_condition(session)).id)
