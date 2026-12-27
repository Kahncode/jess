"""
The first checks (tech §3.3): an item's status changed, and a time passed.

A calendar event's are in `jess.commands.calendars.event_checks`, a thread of emails' in
`jess.commands.mail_follow_ups.condition`.

- `items.status`: its state is the status it saw last. It fires when the status changes to the one it waits for, or,
  waiting for none, on any change. With no state yet, an item already in that status fires at once.
- `time.passed`: fires once its moment has come. It keeps no state.
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.registry import Check, Checked, register_check
from jess.db.models import Item
from jess.db.reminder_models import Condition

ITEM_STATUS = "items.status"
TIME_PASSED = "time.passed"


async def item_status(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:  # noqa: ARG001
    status = (await session.execute(select(Item.status).where(Item.id == condition.item_id))).scalar_one_or_none()
    if status is None:
        return Checked(fire=False, state=saved)
    if condition.status is not None:
        return Checked(fire=status == condition.status and saved != status, state=status)
    return Checked(fire=saved is not None and saved != status, state=status)


async def time_passed(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:  # noqa: ARG001
    assert condition.at is not None  # noqa: S101 - the table's check
    return Checked(fire=now >= condition.at, state=None)


register_check(Check(name=ITEM_STATUS, interval=timedelta(minutes=1), run=item_status))
register_check(Check(name=TIME_PASSED, interval=timedelta(hours=1), run=time_passed))
