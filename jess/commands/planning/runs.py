"""The planner's runs (`plan_runs`): one at a time, each kept with its result. History: no command writes them."""

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES
from jess.commands.layer import CommandError
from jess.commands.planning.result import DidNotFit, PlanResult, Refusal
from jess.db.item_models import Item
from jess.db.planning_models import PlanException, PlanRun
from jess.db.user import require_user
from jess.solver.types import WhyNot


class PlanRunKind(StrEnum):
    """Stored: never rename one."""

    REPLAN = "replan"
    EXCEPTION = "exception"


class PlanRunStatus(StrEnum):
    """Stored: never rename one."""

    RUNNING = "running"
    PLANNED = "planned"
    REFUSED = "refused"
    # Cut short by an update, a crash or a stopped worker: nothing it had under way stays
    INTERRUPTED = "interrupted"


class PlanRunView(BaseModel):
    id: UUID
    kind: PlanRunKind
    status: PlanRunStatus
    # What an exception is for
    item_id: UUID | None
    rule_id: UUID | None
    place_at: datetime | None
    # What it wrote, for its one undo; None when nothing changed
    change_set_id: UUID | None
    result: PlanResult | None
    refusal: Refusal | None
    created_at: datetime
    finished_at: datetime | None


class PlanView(BaseModel):
    # The one under way
    running: PlanRunView | None
    # The last replan that ended, planned or refused
    last: PlanRunView | None
    # What didn't fit in the last plan and still has no way out taken
    did_not_fit: list[DidNotFit]


class PlanningNowError(CommandError):
    code = "planning_now"

    def __init__(self) -> None:
        super().__init__("I'm planning already: try again in a moment")


# Its job is queued, or a worker that is still there has it (`jess.commands.runs.starting`)
_LIVE = """EXISTS (
    SELECT 1 FROM procrastinate_jobs j
    WHERE j.id = plan_runs.job_id AND (j.status = 'todo' OR (j.status = 'doing' AND j.worker_id IS NOT NULL))
)"""
_INTERRUPTED = text(
    f"UPDATE plan_runs SET status = 'interrupted', finished_at = now() WHERE status = 'running' AND NOT {_LIVE}"  # noqa: S608 - a constant
)


async def end_interrupted(session: AsyncSession) -> None:
    """Before a new one starts: a run that was cut short holds nothing back."""
    await session.execute(_INTERRUPTED)


async def new_run(session: AsyncSession, run_id: UUID, kind: PlanRunKind, **what: Any) -> None:  # noqa: ANN401 - its columns
    """Refused while another is under way: two asked for at once are caught here."""
    values = {
        "id": run_id,
        "user_id": await require_user(session),
        "kind": kind,
        "status": PlanRunStatus.RUNNING,
    } | what
    try:
        async with session.begin_nested():
            await session.execute(insert(PlanRun).values(**values))
    except IntegrityError as error:
        raise PlanningNowError from error
    await _tell(session)


async def running(session: AsyncSession) -> PlanRunView | None:
    query = select(PlanRun).where(PlanRun.status == PlanRunStatus.RUNNING, text(_LIVE))
    return _view((await session.execute(query)).scalar_one_or_none())


async def read_run(session: AsyncSession, run_id: UUID) -> PlanRunView | None:
    query = select(PlanRun).where(PlanRun.id == run_id).execution_options(populate_existing=True)
    return _view((await session.execute(query)).scalar_one_or_none())


async def is_running(session: AsyncSession, run_id: UUID) -> bool:
    """Whether the run is still this job's to end. Its row is locked until the transaction ends."""
    query = select(PlanRun.status).where(PlanRun.id == run_id).with_for_update()
    return (await session.execute(query)).scalar_one_or_none() == PlanRunStatus.RUNNING


async def end_run(
    session: AsyncSession,
    run_id: UUID,
    *,
    result: PlanResult | None = None,
    refusal: Refusal | None = None,
    change_set_id: UUID | None = None,
) -> None:
    status: Literal[PlanRunStatus.PLANNED, PlanRunStatus.REFUSED] = (
        PlanRunStatus.PLANNED if result else PlanRunStatus.REFUSED
    )
    values = {
        "status": status,
        "result": result.model_dump(mode="json") if result else None,
        "refusal": refusal.model_dump(mode="json") if refusal else None,
        "change_set_id": change_set_id,
        "finished_at": func.now(),
    }
    ended = update(PlanRun).where(PlanRun.id == run_id, PlanRun.status == PlanRunStatus.RUNNING)
    await session.execute(ended.values(**values))
    await _tell(session)


async def _tell(session: AsyncSession) -> None:
    await session.execute(text("SELECT jess_plan_changed()"))


def _view(row: PlanRun | None) -> PlanRunView | None:
    return None if row is None else PlanRunView.model_validate(row, from_attributes=True)


async def read_plan(session: AsyncSession, now: datetime) -> PlanView:
    ended = select(PlanRun).where(PlanRun.kind == PlanRunKind.REPLAN, PlanRun.status.in_(("planned", "refused")))
    last = _view((await session.execute(ended.order_by(PlanRun.id.desc()).limit(1))).scalar_one_or_none())
    planned = ended.where(PlanRun.status == PlanRunStatus.PLANNED).order_by(PlanRun.id.desc()).limit(1)
    plan = _view((await session.execute(planned)).scalar_one_or_none())
    left = await _still_left(session, plan.result, now) if plan and plan.result else []
    return PlanView(running=await running(session), last=last, did_not_fit=left)


async def _still_left(session: AsyncSession, result: PlanResult, now: datetime) -> list[DidNotFit]:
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
