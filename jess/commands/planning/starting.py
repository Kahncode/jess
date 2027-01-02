"""Starting a run of the planner, on your word: its row and its job, in the request's transaction."""

import uuid
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.items.common import OPEN_STATUSES, ItemDroppedError, Status, get_item
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.planning.gathering import Horizon
from jess.commands.planning.replanning import run_plan
from jess.commands.planning.runs import (
    PlanningNowError,
    PlanRunKind,
    PlanRunStatus,
    PlanRunView,
    end_interrupted,
    new_run,
    read_run,
    running,
)
from jess.commands.planning.tasks import read_wanted
from jess.commands.scheduling.kinds import LimitDayRule
from jess.commands.scheduling.rules import list_rules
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


class NothingToKeepError(CommandError):
    """The day isn't one that is planned, or is over, or no limit of yours gives way on it."""

    code = "nothing_to_keep"

    def __init__(self) -> None:
        super().__init__("Only a day that is planned, with a limit that holds when possible, can be kept to it")


class NoJessCalendarError(CommandError):
    code = "no_jess_calendar"

    def __init__(self) -> None:
        super().__init__("There is no calendar to write a plan in yet")


class NothingToPlanError(CommandError):
    code = "nothing_to_plan"

    def __init__(self) -> None:
        super().__init__("There is no task to plan yet")


class NoSuchPlanError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such plan to keep")


async def start_replan(session: AsyncSession, week: date | None = None) -> PlanRunView:
    """The replan under way, if there is one. `week`: only from that week on, by its first day."""
    await end_interrupted(session)
    if (now := await running(session)) is not None:
        if now.kind is PlanRunKind.REPLAN and week in (None, now.week):
            return now
        raise PlanningNowError
    return await _start(session, PlanRunKind.REPLAN, week=week)


async def keep_to_limit(session: AsyncSession, day: date, now: datetime) -> PlanRunView:
    """
    Plan again with that day's limit held, whatever is urgent. Its one undo gives the day its freedom and the plan back.

    What it is asked for is kept once the plan is written: a run that is refused changes nothing.
    """
    horizon = await Horizon.read(session, now)
    gives_way = any(
        isinstance(each.parameters, LimitDayRule) and each.parameters.holds_on(day)
        for each in await list_rules(session)
        if each.strength.value == Strength.WHEN_POSSIBLE
    )
    if day not in horizon.days or day < now.astimezone(horizon.zone).date() or not gives_way:
        raise NothingToKeepError
    await end_interrupted(session)
    if (under_way := await running(session)) is not None:
        if under_way.keep_day == day:
            return under_way
        raise PlanningNowError
    return await _start(session, PlanRunKind.REPLAN, keep_day=day)


async def replan_in_run(session: AsyncSession, run_id: UUID, week: date | None = None) -> UUID:
    """A replan that an agent run carries out itself, with no job: it writes in the run's lease and change set."""
    await end_interrupted(session)
    if await running(session) is not None:
        raise PlanningNowError
    plan_id = uuid.uuid7()
    await new_run(session, plan_id, PlanRunKind.REPLAN, asked_by_run_id=run_id, week=week)
    return plan_id


async def preview_plan(session: AsyncSession, now: datetime) -> PlanRunView:
    """The first plan, to show: nothing of it is written. The one under way, if there is one."""
    if await jess_calendar(session) is None:
        raise NoJessCalendarError
    horizon = await Horizon.read(session, now)
    if not await read_wanted(session, horizon.first, horizon.weeks, horizon.zone):
        raise NothingToPlanError
    await end_interrupted(session)
    if (under_way := await running(session)) is not None:
        if under_way.kind is PlanRunKind.PREVIEW:
            return under_way
        raise PlanningNowError
    return await _start(session, PlanRunKind.PREVIEW)


async def keep_plan_shown(session: AsyncSession, run_id: UUID) -> PlanRunView:
    """
    Your yes to a plan shown: its run writes it, and is a replan then.

    When something changed since, it ends as a preview again, with a new plan and nothing written.
    """
    shown = await read_run(session, run_id)
    if shown is None or shown.kind is not PlanRunKind.PREVIEW or shown.status is not PlanRunStatus.PLANNED:
        raise NoSuchPlanError
    await end_interrupted(session)
    if (under_way := await running(session)) is not None:
        if under_way.keeps == run_id:
            return under_way
        raise PlanningNowError
    return await _start(session, PlanRunKind.PREVIEW, keeps=run_id)


async def allow_exception(session: AsyncSession, item_id: UUID, rule_id: UUID, starts_at: datetime) -> PlanRunView:
    """Place the task at the time shown, against this one rule. The run says so when it is no longer free."""
    item = await get_item(session, item_id)
    if item.status == Status.DROPPED:
        raise ItemDroppedError(item)
    query = select(SchedulingRule.strength).where(SchedulingRule.id == rule_id)
    if (strength := (await session.execute(query)).scalar_one_or_none()) is None:
        raise NoSuchRuleError
    if strength != Strength.ASK_FIRST or item.status not in OPEN_STATUSES:
        raise NoExceptionError
    await end_interrupted(session)
    if await running(session) is not None:
        raise PlanningNowError
    return await _start(session, PlanRunKind.EXCEPTION, item_id=item_id, rule_id=rule_id, place_at=starts_at)


async def _start(session: AsyncSession, kind: PlanRunKind, **what: UUID | datetime | date | None) -> PlanRunView:
    run_id = uuid.uuid7()
    job_id = await defer(session, run_plan, run_id=str(run_id))
    await new_run(session, run_id, kind, job_id=job_id, **what)
    run = await read_run(session, run_id)
    assert run is not None  # noqa: S101 - just written
    return run
