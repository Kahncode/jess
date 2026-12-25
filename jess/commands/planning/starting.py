"""Starting a run of the planner, on your word: its row and its job, in the request's transaction."""

import uuid
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemDroppedError, Status, get_item
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.planning.replanning import run_plan
from jess.commands.planning.runs import (
    PlanningNowError,
    PlanRunKind,
    PlanRunView,
    end_interrupted,
    new_run,
    read_run,
    running,
)
from jess.db.scheduling_models import SchedulingRule
from jess.jobs import defer
from jess.solver.types import Strength


class NoSuchRuleError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such rule")


class NoExceptionError(CommandError):
    """Only a rule that asks first can be broken, and only for something still to do."""

    code = "no_exception"

    def __init__(self) -> None:
        super().__init__("Only a rule that says to ask first can have an exception, for a task that isn't finished")


async def start_replan(session: AsyncSession) -> PlanRunView:
    """The replan under way, if there is one."""
    await end_interrupted(session)
    if (now := await running(session)) is not None:
        if now.kind is PlanRunKind.REPLAN:
            return now
        raise PlanningNowError
    return await _start(session, PlanRunKind.REPLAN)


async def allow_exception(session: AsyncSession, item_id: UUID, rule_id: UUID, starts_at: datetime) -> PlanRunView:
    """Place the task at the time shown, against this one rule. The run says so when it is no longer free."""
    item = await get_item(session, item_id)
    if item.status == Status.DROPPED:
        raise ItemDroppedError(item.title)
    query = select(SchedulingRule.strength).where(SchedulingRule.id == rule_id)
    if (strength := (await session.execute(query)).scalar_one_or_none()) is None:
        raise NoSuchRuleError
    if strength != Strength.ASK_FIRST or item.status not in OPEN_STATUSES:
        raise NoExceptionError
    await end_interrupted(session)
    if await running(session) is not None:
        raise PlanningNowError
    return await _start(session, PlanRunKind.EXCEPTION, item_id=item_id, rule_id=rule_id, place_at=starts_at)


async def _start(session: AsyncSession, kind: PlanRunKind, **what: UUID | datetime) -> PlanRunView:
    run_id = uuid.uuid7()
    job_id = await defer(session, run_plan, run_id=str(run_id))
    await new_run(session, run_id, kind, job_id=job_id, **what)
    run = await read_run(session, run_id)
    assert run is not None  # noqa: S101 - just written
    return run
