"""The routines' last runs, as Automations shows them (`jess.commands.automations`)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import RunResult
from jess.db.time_models import Run

# The runs shown per routine, the latest first
RUNS_SHOWN = 10


class RunView(BaseModel):
    id: UUID
    # What started it: its wake, or a test-fire
    trigger: Literal["wake", "test_fire"]
    status: Literal["running", "finished", "interrupted", "skipped", "blocked", "missed", "stopped"]
    # Set once it finished; an interrupted, skipped, blocked, missed or stopped run has none
    result: RunResult | None
    output: str | None
    # The time it was for, when it came due while Jess was offline: it ran late, or was missed
    late_for: datetime | None
    started_at: datetime
    finished_at: datetime | None


async def last_runs(session: AsyncSession) -> dict[str, list[RunView]]:
    """The last runs of each routine, by its name, the latest first."""
    rank = func.row_number().over(partition_by=Run.routine, order_by=Run.started_at.desc())
    ranked = select(Run, rank.label("rank")).where(Run.routine.is_not(None)).subquery()
    latest = select(Run).join(ranked, ranked.c.id == Run.id).where(ranked.c.rank <= RUNS_SHOWN)
    runs: dict[str, list[RunView]] = {}
    for run in (await session.execute(latest.order_by(Run.started_at.desc()))).scalars():
        runs.setdefault(run.of_routine, []).append(RunView.model_validate(run, from_attributes=True))
    return runs
