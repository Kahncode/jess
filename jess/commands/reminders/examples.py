"""Reminders set up for the commands' examples (`Command.example`)."""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.specs import ItemStatusIs, OnCondition
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, execute
from jess.commands.reminders.commands import AddReminder
from jess.commands.reminders.views import At, ReminderView
from jess.commands.series import clock


async def example_at(session: AsyncSession, title: str = "Call the bank") -> ReminderView:
    """A reminder in an hour, on a new item."""
    item = await example_item(session, title)
    at = clock.now().replace(microsecond=0) + timedelta(hours=1)
    return (await execute(session, AddReminder(item_id=item.id, when=At(at=at)), actor=Actor.YOU)).value


async def example_condition(session: AsyncSession) -> AddReminder:
    """A reminder on "Tell the team", when "Book the room" is done, or in a week."""
    room = await example_item(session, "Book the room")
    team = await example_item(session, "Tell the team", space_id=room.space_id)
    deadline = clock.now().replace(microsecond=0) + timedelta(days=7)
    return AddReminder(item_id=team.id, when=OnCondition(condition=ItemStatusIs(item_id=room.id), deadline=deadline))


async def example_on_condition(session: AsyncSession) -> ReminderView:
    return (await execute(session, await example_condition(session), actor=Actor.YOU)).value
