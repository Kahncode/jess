"""The plan as the Week shows it: the run under way, the last replan, and what still doesn't fit."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.items.common import OPEN_STATUSES
from jess.commands.planning.displaced import Displaced, read_displaced
from jess.commands.planning.gathering import Horizon
from jess.commands.planning.lengths import lengths
from jess.commands.planning.result import DayOverLimit, DidNotFit, PlanResult
from jess.commands.planning.runs import PlanRunKind, PlanRunStatus, PlanRunView, find_run, running
from jess.commands.planning.sources import read_blocks, read_titles
from jess.commands.planning.tasks import read_wanted
from jess.commands.series.engine import NoTimeZoneError, home_zone
from jess.db.item_models import Item
from jess.db.models import ChangeSet
from jess.db.planning_models import PlanException, PlanRun
from jess.solver.types import WhyNot


class PlanView(BaseModel):
    # The one under way
    running: PlanRunView | None
    # The last replan that ended, planned or refused
    last: PlanRunView | None
    # What didn't fit in the last plan and still has no way out taken
    did_not_fit: list[DidNotFit]
    # The days still to come that the plan makes longer than your limit, for work that is still to do
    over_limit: list[DayOverLimit]
    # The titles of what those wait for, by id
    titles: dict[UUID, str]
    # What Jess moved since because an appointment came on it, the latest first
    displaced: list[Displaced]
    # How many tasks with a length have no time yet, of those a replan would plan
    to_plan: int


async def read_plan(session: AsyncSession, now: datetime) -> PlanView:
    ended = select(PlanRun).where(PlanRun.kind == PlanRunKind.REPLAN, PlanRun.status.in_(("planned", "refused")))
    last = await find_run(session, ended.order_by(PlanRun.id.desc()).limit(1))
    planned = ended.where(PlanRun.status == PlanRunStatus.PLANNED, *_in_force()).order_by(PlanRun.id.desc()).limit(1)
    plan = await find_run(session, planned)
    left = await still_left(session, plan.result, now) if plan and plan.result else []
    since = plan.finished_at if plan else None
    return PlanView(
        running=await running(session),
        last=last,
        did_not_fit=left,
        over_limit=await _still_over(session, plan.result, now) if plan and plan.result else [],
        titles=await read_titles(session, {each for out in left for each in out.waits_for}),
        displaced=await read_displaced(session, since, now) if since else [],
        to_plan=await _to_plan(session, now),
    )


def _in_force() -> tuple[ColumnElement[bool], ...]:
    """Undone, the plan before it is there again; and a replan since that changed nothing was about the undone one."""
    undone = exists().where(ChangeSet.undoes == PlanRun.change_set_id)
    before, undo = aliased(PlanRun), aliased(ChangeSet)
    about_it = exists().where(
        PlanRun.change_set_id.is_(None),
        before.id < PlanRun.id,
        undo.undoes == before.change_set_id,
        undo.created_at > PlanRun.created_at,
    )
    return ~undone, ~about_it


async def _to_plan(session: AsyncSession, now: datetime) -> int:
    try:
        horizon = await Horizon.read(session, now)
    except NoTimeZoneError:
        return 0
    wanted = await read_wanted(session, horizon.first, horizon.weeks, horizon.zone)
    today = now.astimezone(horizon.zone).date()
    blocks = await read_blocks(session, {each.id for each in wanted}, horizon.starts_at, today)
    later = {each.id for each in wanted if each.from_at is not None and each.from_at >= horizon.ends_at}
    minutes = lengths(wanted, blocks, horizon.ends_at, now, skipped=lambda each: each.id in later)
    planned = {each.item_id for each in blocks if each.ends_at is not None and each.ends_at > now}
    return sum(length is not None and each not in planned for each, length in minutes.items())


async def _still_over(session: AsyncSession, result: PlanResult, now: datetime) -> list[DayOverLimit]:
    """Without the days that are over, and what was finished or dropped since."""
    if not result.over_limit:
        return []
    today = now.astimezone(await home_zone(session)).date()
    ids = {each.item_id for day in result.over_limit for each in day.because}
    query = select(Item.id).where(Item.id.in_(ids), Item.status.in_(OPEN_STATUSES))
    to_do = set((await session.execute(query)).scalars())
    found = []
    for each in result.over_limit:
        because = tuple(task for task in each.because if task.item_id in to_do)
        if each.day >= today and because:
            found.append(each.model_copy(update={"because": because}))
    return found


async def still_left(session: AsyncSession, result: PlanResult, now: datetime) -> list[DidNotFit]:
    """Without what was finished, dropped, moved to a later week, given a length or allowed its exception since."""
    ids = [each.item_id for each in result.did_not_fit]
    query = select(Item.id, Item.status, Item.plan_from, Item.estimate_min).where(Item.id.in_(ids))
    items = {row.id: row for row in await session.execute(query)}
    allowed = select(PlanException.item_id, PlanException.rule_id).where(PlanException.until > now)
    exceptions = {(item_id, rule_id) for item_id, rule_id in await session.execute(allowed)}

    def left(out: DidNotFit) -> bool:
        item = items.get(out.item_id)
        if item is None or item.status not in OPEN_STATUSES or _moved_later(item.plan_from, out.plan_from):
            return False
        if out.exception is not None and (out.item_id, out.exception.rule_id) in exceptions:
            return False
        return out.why is not WhyNot.NO_LENGTH or item.estimate_min is None

    return [each for each in result.did_not_fit if left(each)]


def _moved_later(plan_from: date | None, then: date | None) -> bool:
    return plan_from is not None and (then is None or plan_from > then)
