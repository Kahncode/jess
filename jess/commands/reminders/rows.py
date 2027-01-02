"""
Writing reminders, in the change set of the command that sets them: a reminder, or an item made with its wake.

Refused: a time that has passed, a reminder before a due date on an item with none, a condition that holds already,
and any reminder on an item done or dropped.
"""

import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.setting import add_condition, refuse_past, remove_condition
from jess.commands.items.common import ItemClosedError, Status, get_item, quoted
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.reminders.views import At, BeforeDue, ReminderWhen
from jess.commands.series.engine import ZoneMode, active_series, oldest_open
from jess.commands.zones import current_zone
from jess.db.models import Item
from jess.db.reminder_models import Reminder
from jess.db.user import require_user


class NoDueDateError(CommandError):
    code = "no_due_date"

    def __init__(self, title: str) -> None:
        super().__init__(f"{quoted(title)} has no due date")


async def remindable(session: AsyncSession, item_id: UUID) -> Item:
    item = await get_item(session, item_id, lock=True)
    if item.status in {Status.DONE, Status.DROPPED}:
        raise ItemClosedError(item)
    return item


async def _before_due(session: AsyncSession, item: Item) -> None:
    """A due date to count from, and the zone it is in: the series' own, or yours."""
    series = await active_series(session, item.id)
    if series is not None and await oldest_open(session, item.id) is not None:
        if series.zone_mode != ZoneMode.FIXED:
            await current_zone(session)
        return
    if item.due is None:
        raise NoDueDateError(item.title)
    await current_zone(session)


async def columns(session: AsyncSession, item: Item, when: ReminderWhen) -> dict[str, Any]:
    """The reminder's columns for `when`, its condition written first."""
    values: dict[str, Any] = {"kind": when.kind, "at": None, "days_before": None, "time_of_day": None}
    values |= {"condition_id": None, "snoozed_until": None, "last_for": None, "last_local": None}
    values |= {"occurrence_id": None}
    if isinstance(when, At):
        await refuse_past(session, when.at)
        return values | {"at": when.at}
    if isinstance(when, BeforeDue):
        await _before_due(session, item)
        return values | {"days_before": when.days_before, "time_of_day": when.at}
    return values | {"condition_id": await add_condition(session, when)}


async def add_reminder(session: AsyncSession, item: Item, when: ReminderWhen) -> UUID:
    reminder_id = uuid.uuid7()
    values = await columns(session, item, when)
    await session.execute(
        insert(Reminder).values(id=reminder_id, user_id=await require_user(session), item_id=item.id, **values)
    )
    return reminder_id


async def change_reminder(session: AsyncSession, reminder: Reminder, item: Item, when: ReminderWhen) -> None:
    """Replace when it comes: a condition it had goes, a new one is written. It comes again, as new."""
    old_condition = reminder.condition_id
    values = await columns(session, item, when)
    await session.execute(update(Reminder).where(Reminder.id == reminder.id).values(**values))
    if old_condition is not None:
        await remove_condition(session, old_condition)


class ReminderNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such reminder")


async def get_reminder(session: AsyncSession, reminder_id: UUID, *, lock: bool = False) -> Reminder:
    query = select(Reminder).where(Reminder.id == reminder_id).execution_options(populate_existing=True)
    reminder = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if reminder is None:
        raise ReminderNotFoundError
    return reminder
