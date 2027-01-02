"""
The tools on your plan (features §7): read it, plan the week again, and move a block of the Jess calendar.

A replan is the planner's own run, carried out here in the lease of the run that asked: the solver places the blocks,
and they are written, with their events, in the change set of the run's turn.
"""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.items.common import ItemView
from jess.commands.layer import Actor, execute
from jess.commands.planning.cards import ClosePlanCards
from jess.commands.planning.moving import MoveBlock, UnpinBlock, move_block
from jess.commands.planning.replanning import plan
from jess.commands.planning.result import DayOverLimit, DidNotFit, PlanResult, Refusal
from jess.commands.planning.runs import PlanRunStatus, read_run
from jess.commands.planning.starting import replan_in_run
from jess.commands.planning.view import read_plan
from jess.commands.planning.ways_out import MoveToNextWeek, next_week
from jess.commands.planning.writing import WritePlan
from jess.outside.sources import Whose, declare
from jess.tools.registry import CHATS, Call, Nothing, Result, command_tool, tool


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanNow(BaseModel):
    # When the last replan ended, null before the first
    planned_at: datetime | None
    # A replan is under way
    planning: bool
    did_not_fit: list[DidNotFit]
    # The days longer than the daily limit now, by how much and for what. Null: the calendars can't be read
    over_limit: list[DayOverLimit] | None
    # The titles of what those wait for, by id
    titles: dict[UUID, str]
    # How many tasks with a length have no time yet
    to_plan: int


# Its titles are by the ids of their items, which say whose they are
declare(PlanNow, Whose.YOURS)


class Replanned(BaseModel):
    """What the replan did, or why it did nothing."""

    result: PlanResult | None
    refusal: Refusal | None


class BlockMoved(BaseModel):
    model_config = ConfigDict(extra="forbid")
    block_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.starts_at.replace(microsecond=0) >= self.ends_at.replace(microsecond=0):
            msg = "A block ends after it starts"
            raise ValueError(msg)
        return self


class ItemLater(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID


@tool(
    "plan_read",
    "Read what the last replan left out and why, which days are longer than the limit and for what, and how many tasks have no time yet.",
    NoArguments,
    answers=PlanNow,
)
async def read(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        now = await read_plan(session, call.clock())
    found = PlanNow(
        planned_at=now.last.finished_at if now.last else None,
        planning=now.running is not None,
        did_not_fit=now.did_not_fit,
        over_limit=now.over_limit,
        titles=now.titles,
        to_plan=now.to_plan,
    )
    return Result(f"Read the plan: {len(now.did_not_fit)} didn't fit", found)


@tool(
    "plan_replan",
    "Plan the week again: the solver places every task around the events, the rules and the pinned blocks, and the"
    " blocks are written to the Jess calendar.",
    NoArguments,
    given_to=CHATS,
    answers=Replanned,
    commands=(WritePlan, ClosePlanCards, RaiseDecision),
)
async def replan(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        run_id = await replan_in_run(session, call.held.id)
    await plan(call.work, call.held.client, run_id, call.clock)
    async with call.transaction() as session:
        ended = await read_run(session, run_id)
    assert ended is not None  # noqa: S101 - written above
    said = "Planned the week" if ended.status is PlanRunStatus.PLANNED else "Nothing was planned"
    return Result(said, Replanned(result=ended.result, refusal=ended.refusal))


@tool(
    "blocks_move",
    "Move a planned block to another time, with its event. It is then pinned: a replan leaves it there.",
    BlockMoved,
    given_to=CHATS,
    answers=Nothing,
    commands=(MoveBlock,),
)
async def move(call: Call, to: BlockMoved) -> Result:
    async with call.transaction() as session:
        client, now = call.held.client, call.clock()
        times = to.starts_at, to.ends_at
        done = await move_block(session, client, to.block_id, *times, now=now, actor=Actor.JESS)
    return Result(done.summary or "It is there already", Nothing())


@tool(
    "plan_next_week",
    "Leave a task for the first week after those planned.",
    ItemLater,
    given_to=CHATS,
    answers=ItemView,
    commands=(MoveToNextWeek,),
)
async def leave_for_later(call: Call, wanted: ItemLater) -> Result:
    async with call.transaction() as session:
        week = await next_week(session, call.clock())
        command = MoveToNextWeek(item_id=wanted.item_id, week=week)
        done = await execute(session, command, actor=Actor.JESS)
    content: ItemView = done.value
    return Result(done.summary or "It is for then already", content)


command_tool(
    UnpinBlock, "blocks_unpin", "Let the next replan move a pinned block again.", answers=Nothing, given_to=CHATS
)
