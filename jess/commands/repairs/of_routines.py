"""The scripts that broke in each routine, and what became of them, as its page in Automations shows them (D171)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.decisions.views import DecisionState
from jess.commands.money import Dollars
from jess.db.library_models import LibraryFile
from jess.db.model_models import CostEntry
from jess.db.models import Decision
from jess.db.repair_models import ScriptRepair
from jess.db.time_models import Run
from jess.library.tree import script_path

# Shown for each routine, as many as its runs
_SHOWN = 10


type RepairState = Literal["mending", "mended", "stuck", "ended"]


class RepairView(BaseModel):
    id: UUID
    # What the script does, in its own plain words. Empty: it is gone
    does: str
    # `mending`: at it now. `stuck`: the tries are over. `ended`: nothing could be tried, as at a spending limit
    state: RepairState
    # The one under way, or how many there were
    tries: int
    broke_at: datetime
    ended_at: datetime | None
    # The card that asks you what to do, while it is open
    decision_id: UUID | None
    # What its models cost so far
    cost: Dollars = Decimal(0)


async def repairs_of_routines(session: AsyncSession) -> dict[str, list[RepairView]]:
    """By the name each routine runs as, the latest first."""
    rank = func.row_number().over(partition_by=ScriptRepair.routine, order_by=ScriptRepair.id.desc())
    ranked = select(ScriptRepair.id, rank.label("rank")).where(ScriptRepair.routine.is_not(None)).subquery()
    query = (
        select(ScriptRepair, Run.status, Decision.state)
        .join(ranked, ranked.c.id == ScriptRepair.id)
        .join(Run, Run.id == ScriptRepair.run_id)
        .outerjoin(Decision, Decision.id == ScriptRepair.decision_id)
        .where(ranked.c.rank <= _SHOWN)
        .order_by(ScriptRepair.id.desc())
        .execution_options(populate_existing=True)
    )
    rows = (await session.execute(query)).all()
    if not rows:
        return {}
    does = dict((await session.execute(select(LibraryFile.path, LibraryFile.description))).all())
    costs = await _costs(session, [repair.id for repair, _, _ in rows])
    found: dict[str, list[RepairView]] = {}
    for repair, run, card in rows:
        # Its process was cut short, so nobody is at it
        cut = repair.state == "mending" and run != "running"
        view = RepairView(
            id=repair.id,
            does=does.get(script_path(repair.script)) or "",
            state=cast("RepairState", "ended" if cut else repair.state),
            tries=repair.tries,
            broke_at=repair.created_at,
            ended_at=repair.ended_at,
            decision_id=repair.decision_id if card == DecisionState.OPEN else None,
            cost=costs.get(repair.id, Decimal(0)),
        )
        found.setdefault(str(repair.routine), []).append(view)
    return found


async def _costs(session: AsyncSession, repair_ids: list[UUID]) -> dict[UUID, Decimal]:
    """Of the runs that mended, which the run whose work waits started meanwhile, and of the readers those started."""
    mends, reads = aliased(Run), aliased(Run)
    meanwhile = mends.started_at.between(ScriptRepair.created_at, func.coalesce(ScriptRepair.ended_at, func.now()))
    query = (
        select(ScriptRepair.id, func.sum(func.coalesce(CostEntry.cost, CostEntry.reserved)))
        .join(mends, (mends.parent_run_id == ScriptRepair.run_id) & (mends.kind == "model") & meanwhile)
        .join(CostEntry, or_(CostEntry.run_id == mends.id, CostEntry.run_id.in_(_started_by(reads, mends))))
        .where(ScriptRepair.id.in_(repair_ids))
        .group_by(ScriptRepair.id)
    )
    return dict((await session.execute(query)).all())


def _started_by(reads: type[Run], mends: type[Run]):  # noqa: ANN202 - a part of a query
    return select(reads.id).where(reads.parent_run_id == mends.id).correlate(mends).scalar_subquery()
