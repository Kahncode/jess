"""Readings of a measure (features §3): what you say it is, and what its script read."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.common import (
    CountedByItselfError,
    GoalNotFoundError,
    Method,
    NoMeasureError,
    Number,
    Source,
    find_measure,
    plain_number,
)
from jess.commands.goals.measuring import SetMeasure
from jess.commands.items.common import Preset, get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.series import clock
from jess.db.fencing import fence_of
from jess.db.goal_models import Measure, MeasureLook, MeasureReading
from jess.db.user import require_user


class NotYetError(CommandError):
    code = "not_yet"

    def __init__(self) -> None:
        super().__init__("A reading is of now, or of before")


class NotItsRunError(CommandError):
    status = 403
    code = "not_its_run"

    def __init__(self) -> None:
        super().__init__("Only the run that looks at a measure writes what its script read")


async def _add(session: AsyncSession, measure: Measure, value: Decimal, source: Source, at: datetime) -> Done[None]:
    ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "measure_id": measure.id}
    await session.execute(insert(MeasureReading).values(**ids, value=value, source=source, read_at=at))
    item = await get_item(session, measure.item_id)
    unit = f" {measure.unit}" if measure.unit else ""
    return Done(f"{quoted(item.title)} is at {plain_number(value)}{unit}", None, space_id=item.space_id)


class AddReading(Command[None]):
    """Where it is, as you say."""

    command = "measures.add_reading"
    item_id: UUID
    value: Number
    # When it was so. None: now
    at: AwareDatetime | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        now = clock.now()
        if self.at is not None and self.at > now:
            raise NotYetError
        await get_item(session, self.item_id)
        if (measure := await find_measure(session, self.item_id, lock=True)) is None:
            raise NoMeasureError
        if measure.method == Method.DERIVED:
            raise CountedByItselfError
        return await _add(session, measure, self.value, Source.YOU, self.at or now)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        measured = await SetMeasure.example(session)
        await execute(session, measured, actor=Actor.YOU)
        return cls(item_id=measured.item_id, value=Decimal("6.5"))


class KeepRead(Command[None]):
    """What its script read. A number alone: it is all that the text it was read from can change, and only here."""

    command = "measures.keep_read"
    measure_id: UUID
    value: Number

    async def apply(self, session: AsyncSession) -> Done[None]:
        measure = await session.get(Measure, self.measure_id, populate_existing=True, with_for_update=True)
        if measure is None:
            raise GoalNotFoundError
        mine = select(MeasureLook.run_id).where(MeasureLook.measure_id == measure.id)
        if (fence := fence_of(session)) is not None and await session.scalar(mine) != fence.run_id:
            raise NotItsRunError
        return await _add(session, measure, self.value, Source.SCRIPT, clock.now())

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        goal = await example_item(session, "Pay off the loan", preset=Preset.GOAL)
        page = "https://bank.example/loan"
        command = SetMeasure(item_id=goal.id, name="What is left", target=Decimal(0), method=Method.SCRIPT, page=page)
        await execute(session, command, actor=Actor.YOU)
        measure = await find_measure(session, goal.id)
        assert measure is not None  # noqa: S101 - just set
        return cls(measure_id=measure.id, value=Decimal(900))
