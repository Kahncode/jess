"""Setting how a goal is measured, and taking that back (features §3, D204). Without one, it is the work done."""

import uuid
from decimal import Decimal
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.common import (
    MeasureName,
    Method,
    NoMeasureError,
    Number,
    Unit,
    close_proposal,
    find_measure,
    plain_number,
)
from jess.commands.items.common import ItemDroppedError, Preset, ReviewRhythm, Status, get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.db.goal_models import Measure, MeasureLook, MeasureReading
from jess.db.user import require_user

DAILY, SOONEST, RAREST = 24 * 60, 15, 7 * 24 * 60
# What makes it another number, whose readings are no longer its own
_OTHER = ("name", "unit", "method", "page", "tool_id", "arguments")


class NotAReadError(CommandError):
    code = "not_a_read"

    def __init__(self) -> None:
        super().__init__("Only a tool of a connected service that reads, and that you have here, can be looked at")


class NewMeasure(BaseModel):
    """A number to reach, and how it is known. One that goes down has a target under its start."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    name: MeasureName
    unit: Unit | None = None
    # Where it is at the start. None: its first reading, or nothing done yet for one counted from tasks
    start: Number | None = None
    target: Number
    method: Method
    # For `asked`: how often
    asked_every: ReviewRhythm | None = None
    # For `script`: the page that says it, or a tool of a connected service that reads, and how often to look
    page: Annotated[str, Field(min_length=1, max_length=2_000)] | None = None
    tool_id: UUID | None = None
    arguments: dict[str, Any] | None = None
    every_min: Annotated[int, Field(ge=SOONEST, le=RAREST)] | None = None

    @model_validator(mode="after")
    def _fits_its_method(self) -> Self:
        if (self.method is Method.ASKED) != (self.asked_every is not None):
            msg = "A number you ask for says how often, and no other does"
            raise ValueError(msg)
        given = (self.page is not None) + (self.tool_id is not None)
        if given != (self.method is Method.SCRIPT) or (self.arguments is not None and self.tool_id is None):
            msg = "A number a script reads is on a page, or from a tool: one of the two, and no other number has any"
            raise ValueError(msg)
        if self.every_min is not None and self.method is not Method.SCRIPT:
            msg = "Only a number a script reads says how often to look"
            raise ValueError(msg)
        if self.target == (self.start if self.method is not Method.DERIVED else self.start or Decimal(0)):
            msg = "The target isn't where it starts"
            raise ValueError(msg)
        return self

    def columns(self) -> dict[str, Any]:
        values = self.model_dump(include=set(NewMeasure.model_fields))
        by_script = self.method is Method.SCRIPT
        return values | {
            "start": self.start or Decimal(0) if self.method is Method.DERIVED else self.start,
            "arguments": self.arguments or {} if self.tool_id is not None else None,
            "every_min": self.every_min or DAILY if by_script else None,
        }


class SetMeasure(Command[None], NewMeasure):
    """Measure it so from now on. Its readings stay while it is the same number."""

    command = "measures.set"
    item_id: UUID
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        item = await get_item(session, self.item_id, lock=True)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item)
        if self.tool_id is not None:
            await self._check_tool(session, self.tool_id)
        values, known = self.columns() | {"tainted": self.tainted}, await find_measure(session, item.id, lock=True)
        if known is None:
            ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": item.id}
            await session.execute(insert(Measure).values(**ids, **values))
        else:
            if any(values[name] != getattr(known, name) for name in _OTHER):
                await session.execute(delete(MeasureReading).where(MeasureReading.measure_id == known.id))
            await session.execute(update(Measure).where(Measure.id == known.id).values(**values))
            # It is looked at anew, also when nothing there said the number before
            await session.execute(delete(MeasureLook).where(MeasureLook.measure_id == known.id))
        await close_proposal(session, item.id)
        unit = f" {self.unit}" if self.unit else ""
        summary = f"{quoted(item.title)} is measured by {self.name}, to {plain_number(self.target)}{unit}"
        return Done(summary, None, space_id=item.space_id)

    async def _check_tool(self, session: AsyncSession, tool_id: UUID) -> None:
        from jess.commands.mcp.apis.asking import check_arguments  # noqa: PLC0415 - connections use the items
        from jess.commands.mcp.using import read_usable  # noqa: PLC0415 - as above

        usable = await read_usable(session, tool_id)
        if usable.pin.acts:
            raise NotAReadError
        check_arguments(usable.pin, self.arguments or {})

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        goal = await example_item(session, "Run a half marathon", preset=Preset.GOAL)
        asked = {"method": Method.ASKED, "asked_every": ReviewRhythm.WEEKLY}
        before = cls.model_validate({"item_id": goal.id, "name": "Longest run", "target": 21} | asked)
        await execute(session, before, actor=Actor.YOU)
        return cls.model_validate(
            {"item_id": goal.id, "name": "Longest run", "unit": "km", "start": 5, "target": 21} | asked
        )


class RemoveMeasure(Command[None]):
    """Back to the work done. Its readings go with it."""

    command = "measures.remove"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        item, known = await get_item(session, self.item_id), await find_measure(session, self.item_id, lock=True)
        if known is None:
            raise NoMeasureError
        # First, so an undo puts the measure back before them
        await session.execute(delete(MeasureReading).where(MeasureReading.measure_id == known.id))
        await session.execute(delete(Measure).where(Measure.id == known.id))
        return Done(f"{quoted(item.title)} is measured by the work done on it", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.goals.readings import AddReading  # noqa: PLC0415 - it reads the measures

        reading = await AddReading.example(session)
        await execute(session, reading, actor=Actor.YOU)
        return cls(item_id=reading.item_id)
