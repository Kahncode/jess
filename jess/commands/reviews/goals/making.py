"""Making a goal in a goals review, in its commands: with its time box, its number, and what it serves."""

from datetime import date
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.measuring import NewMeasure, SetMeasure
from jess.commands.items.common import Preset, Title
from jess.commands.items.create import CreateItem
from jess.commands.items.links import Link, LinkKind

OneLine = Annotated[Title, StringConstraints(pattern=r"^[^\r\n\x00]*$")]


class NewGoal(BaseModel):
    """What you call it, and its number. Without a measure, that is the work done for it."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    title: OneLine
    measure: NewMeasure | None = None


async def make_goal(  # noqa: PLR0913 - what a goal is
    session: AsyncSession, new: NewGoal, preset: Preset, space_id: UUID, box: tuple[date, date], *, tainted: bool
) -> UUID:
    created = CreateItem(
        title=new.title,
        preset=preset,
        space_id=space_id,
        time_box_start=box[0],
        time_box_end=box[1],
        tainted=tainted,
    )
    item_id = (await created.apply(session)).value.id
    if new.measure is not None:
        await SetMeasure(item_id=item_id, tainted=tainted, **dict(new.measure)).apply(session)
    return item_id


async def serve(session: AsyncSession, item_id: UUID, goal_id: UUID) -> None:
    await Link(kind=LinkKind.SERVES, from_item_id=item_id, to_item_id=goal_id).apply(session)
