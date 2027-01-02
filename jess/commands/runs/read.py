"""The routines' last runs, as Automations shows them (`jess.commands.automations`)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.money import Dollars
from jess.commands.runs.answered import AnsweredBy, answered_by
from jess.commands.runs.registry import RunResult
from jess.db.model_models import CostEntry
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
    # What its models cost, calls under way counted at their most
    cost: Dollars = Decimal(0)
    # The models that answered in it
    models: list[AnsweredBy] = []


async def last_runs(session: AsyncSession) -> dict[str, list[RunView]]:
    """The last runs of each routine, by its name, the latest first."""
    rank = func.row_number().over(partition_by=Run.routine, order_by=Run.started_at.desc())
    ranked = select(Run, rank.label("rank")).where(Run.routine.is_not(None)).subquery()
    latest = select(Run).join(ranked, ranked.c.id == Run.id).where(ranked.c.rank <= RUNS_SHOWN)
    shown = (await session.execute(latest.order_by(Run.started_at.desc()))).scalars().all()
    spent = func.sum(func.coalesce(CostEntry.cost, CostEntry.reserved))
    of_runs = select(CostEntry.run_id, spent).where(CostEntry.run_id.in_([run.id for run in shown]))
    costs = dict((await session.execute(of_runs.group_by(CostEntry.run_id))).all())
    answered = await answered_by(session, [run.id for run in shown])
    runs: dict[str, list[RunView]] = {}
    for run in shown:
        view = RunView.model_validate(run, from_attributes=True)
        view.cost, view.models = costs.get(run.id, Decimal(0)), answered.get(run.id, [])
        runs.setdefault(run.of_routine, []).append(view)
    return runs
