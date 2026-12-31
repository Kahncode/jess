"""
`/api/routines`: your routines, their parts and what each run showed (features §10, tech §3.13).

One runs, is skipped, moved, paused and resumed as any routine, by the name in its `runs_as`, at
`/api/automations/routines/{name}`: a new one goes on once its first run there worked.
"""

from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.chat.routines import PartChat, open_part
from jess.chat.turns import Turns
from jess.commands import Actor, execute
from jess.commands.onboarding.progress import OnboardingView
from jess.commands.routines.commands import AddRoutine, ChangeRoutine, RemoveRoutine
from jess.commands.routines.hours import your_hours
from jess.commands.routines.kinds import PART_KINDS
from jess.commands.routines.read import RoutineRunView, routine_run, routine_runs
from jess.commands.routines.rows import get_routine, list_routines
from jess.commands.routines.shipped import KeepShipped
from jess.commands.routines.spec import OwnPart, RoutineSpec, RoutineView
from jess.commands.routines.trying import TriedPart, tried_part, try_part
from jess.commands.series import clock

router = APIRouter(prefix="/routines", tags=["routines"])
_MISSING: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such routine, part, run or page"}
}
_REFUSED: dict[int | str, dict[str, Any]] = {
    **_MISSING,
    HTTPStatus.UNPROCESSABLE_ENTITY: {
        "description": "`unknown_part`, `part_settings`, or `no_place_marked`: the template has no part marked for Jess"
    },
}


class BuiltInPartView(BaseModel):
    """A part Jess builds in. `settings`: what it takes, as JSON Schema."""

    kind: str
    label: str
    # What it shows, in a few words; empty: its label says it
    about: str
    settings: dict[str, Any]


class ShippedKept(BaseModel):
    # Those you turned off on the card
    off: tuple[UUID, ...] = ()


class RoutineListed(RoutineView):
    # The next time its schedule gives by itself, whether it is on, paused, skipped or moved. None: your week has none
    usual_at: datetime | None


@router.get("")
async def get_routines(session: Session) -> list[RoutineListed]:
    """The oldest first."""
    hours, now = await your_hours(session), clock.now()
    return [
        RoutineListed(**each.model_dump(), usual_at=hours.next_time(each.schedule, now))
        for each in await list_routines(session)
    ]


@router.post("", responses=_REFUSED)
async def add_routine(session: Session, body: RoutineSpec) -> Written[RoutineView]:
    return Written.of(await execute(session, AddRoutine(routine=body), actor=Actor.YOU))


@router.get("/parts")
async def get_built_in_parts() -> list[BuiltInPartView]:
    return [
        BuiltInPartView(kind=each.name, label=each.label, about=each.about, settings=each.settings.model_json_schema())
        for each in PART_KINDS.values()
    ]


@router.post("/parts/try", responses=_REFUSED)
async def try_own_part(session: Session, body: OwnPart) -> TriedPart:
    """Try a part of your own before you save it. It only reads: nothing is kept, changed or sent."""
    return await try_part(session, body)


@router.get("/parts/tries/{run_id}", responses=_MISSING)
@unlogged
async def get_tried_part(session: Session, run_id: UUID) -> TriedPart:
    """What the try gives, once it ended."""
    return await tried_part(session, run_id)


@router.get("/runs/{run_id}", responses=_MISSING)
@unlogged
async def get_routine_run(session: Session, run_id: UUID) -> RoutineRunView:
    """What one run showed, as it was then."""
    return await routine_run(session, run_id)


@router.post(
    "/runs/{run_id}/parts/{part_id}/chat",
    responses={**_MISSING, HTTPStatus.CONFLICT: {"description": "`not_a_chat`: Jess does this part by itself"}},
)
@unlogged
async def open_part_chat(request: Request, session: Session, run_id: UUID, part_id: UUID) -> PartChat:
    """The chat of a part of your own, where you left it. The first time, Jess starts it."""
    turns: Turns = request.app.state.turns
    opened = await open_part(session, run_id, part_id)
    await turns.start_after(session, opened.run_id)
    return opened


@router.post("/keep-shipped", responses={HTTPStatus.CONFLICT: {"description": "`not_shipped`: not one Jess came with"}})
async def keep_shipped(session: Session, body: ShippedKept) -> Written[OnboardingView]:
    """The onboarding's card, kept: the morning brief and the evening wrap go on, but for those you turned off."""
    return Written.of(await execute(session, KeepShipped(off=body.off), actor=Actor.YOU))


@router.get("/{routine_id}", responses=_MISSING)
async def get_one_routine(session: Session, routine_id: UUID) -> RoutineView:
    return await get_routine(session, routine_id)


@router.put("/{routine_id}", responses=_REFUSED)
async def change_routine(session: Session, routine_id: UUID, body: RoutineSpec) -> Written[RoutineView]:
    """The routine as it is from now on. A part with its `id` stays, one without is new, one left out goes."""
    return Written.of(await execute(session, ChangeRoutine(routine_id=routine_id, routine=body), actor=Actor.YOU))


@router.delete("/{routine_id}", responses=_MISSING)
async def remove_routine(session: Session, routine_id: UUID) -> Written[None]:
    return Written.of(await execute(session, RemoveRoutine(routine_id=routine_id), actor=Actor.YOU))


@router.get("/{routine_id}/runs", responses=_MISSING)
@unlogged
async def get_routine_runs(
    session: Session, routine_id: UUID, limit: Annotated[int, Query(ge=1, le=100)] = 10
) -> list[RoutineRunView]:
    """What its last runs showed, the latest first."""
    return await routine_runs(session, routine_id, limit)
