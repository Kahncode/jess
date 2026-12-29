"""
`/api/rituals`: your rituals, their parts and what each run showed (features §10, tech §3.13).

A ritual runs, is skipped, moved, paused and resumed as the routine it is, by the name in its `routine`, at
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
from jess.chat.rituals import PartChat, open_part
from jess.chat.turns import Turns
from jess.commands import Actor, execute
from jess.commands.onboarding.progress import OnboardingView
from jess.commands.rituals.commands import AddRitual, ChangeRitual, RemoveRitual
from jess.commands.rituals.hours import your_hours
from jess.commands.rituals.kinds import PART_KINDS
from jess.commands.rituals.read import RitualRunView, ritual_run, ritual_runs
from jess.commands.rituals.rows import get_ritual, list_rituals
from jess.commands.rituals.shipped import KeepShipped
from jess.commands.rituals.spec import OwnPart, RitualSpec, RitualView
from jess.commands.rituals.trying import TriedPart, tried_part, try_part
from jess.commands.series import clock

router = APIRouter(prefix="/rituals", tags=["rituals"])
_MISSING: dict[int | str, dict[str, Any]] = {HTTPStatus.NOT_FOUND: {"description": "No such ritual, part, run or page"}}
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


class RitualListed(RitualView):
    # The next time its schedule gives by itself, whether it is on, paused, skipped or moved. None: your week has none
    usual_at: datetime | None


@router.get("")
async def get_rituals(session: Session) -> list[RitualListed]:
    """The oldest first."""
    hours, now = await your_hours(session), clock.now()
    return [
        RitualListed(**each.model_dump(), usual_at=hours.next_time(each.schedule, now))
        for each in await list_rituals(session)
    ]


@router.post("", responses=_REFUSED)
async def add_ritual(session: Session, body: RitualSpec) -> Written[RitualView]:
    return Written.of(await execute(session, AddRitual(ritual=body), actor=Actor.YOU))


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
async def get_ritual_run(session: Session, run_id: UUID) -> RitualRunView:
    """What one run showed, as it was then."""
    return await ritual_run(session, run_id)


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


@router.get("/{ritual_id}", responses=_MISSING)
async def get_one_ritual(session: Session, ritual_id: UUID) -> RitualView:
    return await get_ritual(session, ritual_id)


@router.put("/{ritual_id}", responses=_REFUSED)
async def change_ritual(session: Session, ritual_id: UUID, body: RitualSpec) -> Written[RitualView]:
    """The ritual as it is from now on. A part with its `id` stays, one without is new, one left out goes."""
    return Written.of(await execute(session, ChangeRitual(ritual_id=ritual_id, ritual=body), actor=Actor.YOU))


@router.delete("/{ritual_id}", responses=_MISSING)
async def remove_ritual(session: Session, ritual_id: UUID) -> Written[None]:
    return Written.of(await execute(session, RemoveRitual(ritual_id=ritual_id), actor=Actor.YOU))


@router.get("/{ritual_id}/runs", responses=_MISSING)
@unlogged
async def get_ritual_runs(
    session: Session, ritual_id: UUID, limit: Annotated[int, Query(ge=1, le=100)] = 10
) -> list[RitualRunView]:
    """What its last runs showed, the latest first."""
    return await ritual_runs(session, ritual_id, limit)
