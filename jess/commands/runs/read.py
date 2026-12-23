"""The routines and their last runs, as the Automations screen reads them (`GET /api/routines`)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import ROUTINES, RunResult
from jess.db.time_models import Routine, Run, Wake

# The runs shown per routine, the latest first
RUNS_SHOWN = 10


class RunView(BaseModel):
    id: UUID
    # What started it: its wake, or a test-fire
    trigger: Literal["wake", "test_fire"]
    status: Literal["running", "finished", "interrupted", "skipped", "blocked", "missed"]
    # Set once it finished; an interrupted, skipped, blocked or missed run has none
    result: RunResult | None
    output: str | None
    # The time it was for, when it came due while Jess was offline: it ran late, or was missed
    late_for: datetime | None
    started_at: datetime
    finished_at: datetime | None


class RoutineView(BaseModel):
    name: str
    # Off until a test-fire of it worked
    on: bool
    # When its wake is next due; None while off, while it runs, or with no next time
    next_at: datetime | None
    runs: list[RunView]


async def _last_runs(session: AsyncSession) -> dict[str, list[RunView]]:
    ranked = select(
        Run, func.row_number().over(partition_by=Run.routine, order_by=Run.started_at.desc()).label("rank")
    ).subquery()
    latest = select(Run).join(ranked, ranked.c.id == Run.id).where(ranked.c.rank <= RUNS_SHOWN)
    runs: dict[str, list[RunView]] = {}
    for run in (await session.execute(latest.order_by(Run.started_at.desc()))).scalars():
        runs.setdefault(run.routine, []).append(RunView.model_validate(run, from_attributes=True))
    return runs


async def read_routines(session: AsyncSession) -> list[RoutineView]:
    """Every routine registered in code, on or not, by name."""
    rows = await session.execute(
        select(Routine.name, Wake.due_at, Wake.run_id).outerjoin(Wake, Wake.routine_id == Routine.id)
    )
    on = {name: None if run_id else due_at for name, due_at, run_id in rows.all()}
    runs = await _last_runs(session)
    return [
        RoutineView(name=name, on=name in on, next_at=on.get(name), runs=runs.get(name, []))
        for name in sorted(ROUTINES)
    ]
