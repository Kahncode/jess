"""
`/api/automations`: everything Jess does by itself (features §9), and what stops it.

A routine is run now, skipped once, moved once, paused and resumed by its name; a condition or a follow-up is paused
and resumed by its condition. A whole space is paused at `/api/spaces/{id}/pause`. Each is a command, with undo and
an Activity entry, except a routine's first run now, its test-fire, which is only an entry in Activity.
"""

from datetime import date
from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.automations import AutomationView, list_automations
from jess.commands.conditions.pausing import PauseCondition, ResumeCondition
from jess.commands.runs.pausing import MoveNextRoutine, PauseRoutine, ResumeRoutine, SetRoutineSpace, SkipNextRoutine
from jess.commands.runs.registry import RoutineName
from jess.commands.runs.routines import registered, run_or_try

router = APIRouter(prefix="/automations", tags=["automations"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such routine or condition"},
    HTTPStatus.CONFLICT: {"description": "Refused"},
}


class Until(BaseModel):
    # Paused until this day starts at home; None: until resumed
    until: date | None = None


class MoveTo(BaseModel):
    to: AwareDatetime


class InSpace(BaseModel):
    # None: every space
    space_id: UUID | None


@router.get("")
async def get_automations(session: Session) -> list[AutomationView]:
    """Every automation, each in one group, in the groups' order, then by next time."""
    return await list_automations(session)


@router.post("/routines/{name}/run-now", responses=_REFUSED)
async def run_routine_now(session: Session, name: RoutineName) -> Written[None]:
    """Run it now; a routine never on is test-fired, and goes on once that run worked."""
    await registered(session, name)
    return Written.of(await run_or_try(session, name))


@router.post("/routines/{name}/skip-next", responses=_REFUSED)
async def skip_next(session: Session, name: RoutineName) -> Written[AwareDatetime | None]:
    """Skip its next time once: the value is when it runs next."""
    return Written.of(await execute(session, SkipNextRoutine(name=name), actor=Actor.YOU))


@router.post("/routines/{name}/move-next", responses=_REFUSED)
async def move_next(session: Session, name: RoutineName, body: MoveTo) -> Written[None]:
    """Move its next time alone, to before the one after it: the others keep their times."""
    return Written.of(await execute(session, MoveNextRoutine(name=name, to=body.to), actor=Actor.YOU))


@router.post("/routines/{name}/pause", responses=_REFUSED)
async def pause_routine(session: Session, name: RoutineName, body: Until) -> Written[None]:
    return Written.of(await execute(session, PauseRoutine(name=name, until=body.until), actor=Actor.YOU))


@router.post("/routines/{name}/resume", responses=_REFUSED)
async def resume_routine(session: Session, name: RoutineName) -> Written[None]:
    return Written.of(await execute(session, ResumeRoutine(name=name), actor=Actor.YOU))


@router.put("/routines/{name}/space", responses=_REFUSED)
async def set_routine_space(session: Session, name: RoutineName, body: InSpace) -> Written[None]:
    return Written.of(await execute(session, SetRoutineSpace(name=name, space_id=body.space_id), actor=Actor.YOU))


@router.post("/conditions/{condition_id}/pause", responses=_REFUSED)
async def pause_condition(session: Session, condition_id: UUID, body: Until) -> Written[None]:
    """Pause a condition or a follow-up; a reminder you set is refused: it always comes."""
    command = PauseCondition(condition_id=condition_id, until=body.until)
    return Written.of(await execute(session, command, actor=Actor.YOU))


@router.post("/conditions/{condition_id}/resume", responses=_REFUSED)
async def resume_condition(session: Session, condition_id: UUID) -> Written[None]:
    return Written.of(await execute(session, ResumeCondition(condition_id=condition_id), actor=Actor.YOU))
