"""
A way out of what didn't fit (features §7): the task isn't planned before the next week, the first after those planned.

The others are commands of their own: drop (`items.drop`), give a length (`items.change`) and an exception to a firm
rule (`starting.allow_exception`). Each is yours to choose: a run takes none.
"""

from datetime import UTC, date, datetime
from typing import Self
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import (
    OPEN_STATUSES,
    ItemDroppedError,
    ItemView,
    QuotesItemError,
    Status,
    get_item,
    quoted,
    view,
)
from jess.commands.items.create import example_item
from jess.commands.layer import Command, Done
from jess.commands.planning.gathering import Horizon
from jess.commands.planning.settled import settle
from jess.db.item_models import Item


class FinishedError(QuotesItemError):
    code = "finished"

    def __init__(self, item: Item) -> None:
        super().__init__(item, f"{quoted(item.title)} is finished")


class MoveToNextWeek(Command[ItemView]):
    """A task isn't planned before that week. The blocks it has stay."""

    command = "plan.next_week"
    item_id: UUID
    # The first day of the week it moves to
    week: date

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item)
        if item.status not in OPEN_STATUSES:
            raise FinishedError(item)
        await session.execute(update(Item).where(Item.id == item.id).values(plan_from=self.week))
        await settle(session, [item.id])
        item = await get_item(session, item.id)
        return Done(f"Moved {quoted(item.title)} to the week of {self.week:%d/%m}", view(item), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Sort the photos", estimate_min=60)
        return cls(item_id=item.id, week=date(2027, 1, 11))


async def next_week(session: AsyncSession, now: datetime | None = None) -> date:
    """The first day of the first week after those planned, where you are and as your weeks start. Raises `NoTimeZoneError` without a time zone."""
    return (await Horizon.read(session, now or datetime.now(UTC))).next
