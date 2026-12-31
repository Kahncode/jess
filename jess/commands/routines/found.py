"""What the parts before one found, in the same run (tech §3.13): rows, a script's typed answer, or a few lines."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.routines.kinds import PartRow
from jess.db.routine_models import RoutineEvent, RoutineRunPart
from jess.db.time_models import Run

STARTED_BY = "What started it"
# Of what started it, at once
_MOST = 50


class FoundPart(BaseModel):
    part: str
    rows: list[PartRow] = []
    # Typed as the script declares it
    gave: Any = None
    said: str | None = None
    # A run that read someone else's words gave it
    untrusted: bool


class FoundBefore(BaseModel):
    parts: list[FoundPart]

    @property
    def untrusted(self) -> bool:
        return any(each.untrusted or any(row.untrusted for row in each.rows) for each in self.parts)


async def found_before(session: AsyncSession, run_id: UUID, position: int) -> FoundBefore:
    """What started the run, then what each part before this position gave. One that gave nothing isn't there."""
    events = select(RoutineEvent.row).where(RoutineEvent.run_id == run_id).order_by(RoutineEvent.id).limit(_MOST)
    started = [PartRow.model_validate(each) for each in (await session.execute(events)).scalars()]
    query = (
        select(RoutineRunPart, Run)
        .outerjoin(Run, Run.id == RoutineRunPart.part_run_id)
        .where(RoutineRunPart.run_id == run_id, RoutineRunPart.position < position)
        .order_by(RoutineRunPart.position)
        .execution_options(populate_existing=True)
    )
    parts = [_found(part, run) for part, run in (await session.execute(query)).all()]
    first = [FoundPart(part=STARTED_BY, rows=started, untrusted=False)] if started else []
    return FoundBefore(parts=[*first, *(each for each in parts if each.rows or each.said or each.gave is not None)])


def _found(part: RoutineRunPart, run: Run | None) -> FoundPart:
    rows = [PartRow.model_validate(each) for each in part.rows]
    ended = run is not None and run.result == "deliver"
    said = run.output if run is not None and ended and part.script is None else None
    return FoundPart(part=part.name, rows=rows, gave=part.gave, said=said, untrusted=run is not None and run.tainted)


def as_given(found: FoundBefore, takes: dict[str, Any] | None) -> dict[str, Any]:
    """For a script: under `found`, when it takes that."""
    if "found" not in (takes or {}).get("properties", {}):
        return {}
    return {"found": found.model_dump(mode="json")["parts"]}
