"""The planner's runs (`plan_runs`): one at a time, each kept with its result. History: no command writes them."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, exists, func, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.planning.result import PlanResult, Refusal
from jess.db.models import ChangeSet
from jess.db.planning_models import PlanRun
from jess.db.user import require_user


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
    # You undid what it wrote
    undone: bool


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
    return await find_run(session, select(PlanRun).where(PlanRun.status == PlanRunStatus.RUNNING, text(_LIVE)))


async def read_run(session: AsyncSession, run_id: UUID) -> PlanRunView | None:
    return await find_run(session, select(PlanRun).where(PlanRun.id == run_id))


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


async def find_run(session: AsyncSession, query: Select[PlanRun]) -> PlanRunView | None:
    """The one run the query gives."""
    row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        return None
    undone = exists().where(ChangeSet.undoes == row.change_set_id)
    said = {name: getattr(row, name) for name in PlanRunView.model_fields if name != "undone"}
    return PlanRunView.model_validate(said | {"undone": (await session.execute(select(undone))).scalar_one()})
