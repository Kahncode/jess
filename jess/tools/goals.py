"""The goals and their numbers, in a chat (features §3, D204): read, measured, told where they are, and what serves them."""

from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.common import MeasureName, Method, Number, Unit
from jess.commands.goals.measuring import DAILY, RAREST, SOONEST, RemoveMeasure, SetMeasure
from jess.commands.goals.readings import AddReading
from jess.commands.goals.views import (
    GoalDetail,
    GoalNumber,
    GoalView,
    MeasureView,
    list_goals,
    read_goal,
)
from jess.commands.items.common import ReviewRhythm
from jess.commands.items.links import Link, LinkKind, Unlink
from jess.commands.layer import Actor, Command, execute
from jess.db.item_models import ItemLink
from jess.db.time_models import Run
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHAT_ONLY, Call, Result, tool
from jess.tools.watching import target_of

for _kind in (GoalNumber, GoalView, GoalDetail):
    declare(_kind, Whose.ITEM)
declare(MeasureView, Whose.ROW, "page")


class GoalWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # One goal, with its readings. Null: every open one
    item_id: UUID | None = None


class GoalsFound(BaseModel):
    goals: list[GoalView]


@tool(
    "goals_read",
    "How the user's goals go: where each is, where it should be by now, and what measures it. Without a measure, a goal"
    " is at the share of the work done for it. `read_at` says how old a number is: say so when it is old.",
    GoalWanted,
    answers=(GoalsFound, GoalDetail),
    given_to=CHAT_ONLY,
)
async def read(call: Call, wanted: GoalWanted) -> Result:
    async with call.transaction() as session:
        if wanted.item_id is not None:
            goal = await read_goal(session, wanted.item_id)
            return Result(f'Read the goal "{goal.title}"', goal)
        found = await list_goals(session)
    return Result(f"Found {len(found)}", GoalsFound(goals=found))


class MeasureWanted(BaseModel):
    """
    How it is known.

    `asked`: the user says it when asked. `derived`: each task finished for the goal counts for one. `script`: read from a
    page or a service. `work`: no number of its own, but the share of the work done.
    """

    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    how: Annotated[str, Field(pattern=r"^(asked|derived|script|work)$")]
    name: MeasureName | None = None
    unit: Unit | None = None
    # Where it is at the start. Null when they didn't say: its first reading is
    start: Number | None = None
    target: Number | None = None
    asked_every: ReviewRhythm | None = None
    # The page that says it, copied whole from the user's words or from what you read
    address: Annotated[str, Field(max_length=2_000)] | None = None
    # Or one of the tools of a connected service that only read, by its name, with its arguments
    tool: str | None = None
    arguments: dict[str, Any] = {}
    # How often a page or a service is read. A day suits most numbers
    every_min: Annotated[int, Field(ge=SOONEST, le=RAREST)] = DAILY

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if self.how != "work" and (self.name is None or self.target is None):
            msg = "Say what the number is, and the target"
            raise ValueError(msg)
        if (self.how == Method.SCRIPT) != ((self.address is None) != (self.tool is None)):
            msg = "A script reads an address, or a tool of a service, and nothing else does"
            raise ValueError(msg)
        return self


@tool(
    "goals_measure",
    "Set how a goal is measured: a number with its target, and how it is known. Only as the user says. Its dates are the"
    " item's own: its time box, or its due date. One read from a page or a service is read in the background from now on.",
    MeasureWanted,
    answers=GoalDetail,
    given_to=CHAT_ONLY,
    commands=(SetMeasure, RemoveMeasure),
)
async def measure(call: Call, wanted: MeasureWanted) -> Result:
    if wanted.how == "work":
        command: RemoveMeasure | SetMeasure = RemoveMeasure(item_id=wanted.item_id)
    else:
        fields = wanted.model_dump(include={"item_id", "name", "unit", "start", "target", "asked_every"})
        if wanted.how == Method.SCRIPT:
            target = await target_of(call, wanted.address, wanted.tool, wanted.arguments)
            fields |= {"page": target.page, "tool_id": target.tool_id, "every_min": wanted.every_min}
            fields |= {"arguments": target.arguments}
        async with call.transaction() as session:
            tainted = (await session.execute(select(Run.tainted).where(Run.id == call.held.id))).scalar_one()
        command = SetMeasure.model_validate(fields | {"method": wanted.how, "tainted": tainted})
    async with call.transaction() as session:
        return await _done(session, command, wanted.item_id)


class ReadingWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    value: Number
    # When it was so, only when it isn't now
    at: AwareDatetime | None = None


@tool(
    "goals_add_reading",
    "Keep where a goal's number is, as the user says it: a distance run, a weight.",
    ReadingWanted,
    answers=GoalDetail,
    given_to=CHAT_ONLY,
    commands=(AddReading,),
)
async def add_reading(call: Call, wanted: ReadingWanted) -> Result:
    async with call.transaction() as session:
        return await _done(session, AddReading(**wanted.model_dump()), wanted.item_id)


class ServesWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal_id: UUID
    # The task, the project or the objective that serves it
    item_id: UUID
    # False: it no longer does
    serves: bool = True


@tool(
    "goals_serve",
    "Say that a task, a project or an objective serves a goal, or no longer does. What is under a goal serves it already.",
    ServesWanted,
    answers=GoalDetail,
    given_to=CHAT_ONLY,
    commands=(Link, Unlink),
)
async def serve(call: Call, wanted: ServesWanted) -> Result:
    async with call.transaction() as session:
        if wanted.serves:
            link = Link(kind=LinkKind.SERVES, from_item_id=wanted.item_id, to_item_id=wanted.goal_id)
            return await _done(session, link, wanted.goal_id)
        query = select(ItemLink.id).where(ItemLink.kind == LinkKind.SERVES, ItemLink.to_item_id == wanted.goal_id)
        link_id = await session.scalar(query.where(ItemLink.from_item_id == wanted.item_id))
        return await _done(session, None if link_id is None else Unlink(link_id=link_id), wanted.goal_id)


async def _done(session: AsyncSession, command: Command[Any] | None, goal_id: UUID) -> Result:
    """The goal as it is now, read in the command's transaction: when it isn't one, nothing was changed."""
    said = None if command is None else (await execute(session, command, actor=Actor.JESS)).summary
    return Result(said or "Nothing to change", await read_goal(session, goal_id))
