"""`/api/slow-burn`: what you never get to, where it is looked for, and what is left alone (features §11; tech §3.13)."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.slow_burn.commands import (
    BringUpAgain,
    LeaveAlone,
    SlowBurnSpace,
    TurnSlowBurn,
    list_slow_burn_spaces,
)
from jess.commands.slow_burn.finding import NeverGotTo, never_got_to

router = APIRouter(tags=["slow-burn"])


class Turned(BaseModel):
    on: bool


@router.get("/slow-burn")
async def get_never_got_to(session: Session) -> list[NeverGotTo]:
    """What nothing happened to for 4 weeks, in the spaces it is on for, the best candidate first."""
    return await never_got_to(session)


@router.get("/slow-burn/spaces")
async def get_slow_burn_spaces(session: Session) -> list[SlowBurnSpace]:
    """Each space, with whether it is on there. How many a week, and at once, are in `/api/settings`."""
    return await list_slow_burn_spaces(session)


@router.put("/slow-burn/spaces/{space_id}", responses=REFUSED)
async def turn_slow_burn(session: Session, space_id: UUID, body: Turned) -> Written[SlowBurnSpace]:
    return await run(session, TurnSlowBurn(space_id=space_id, on=body.on))


@router.post("/items/{item_id}/leave-alone", responses=REFUSED)
async def leave_alone(session: Session, item_id: UUID) -> Written[None]:
    """Never bring it up again as something you never get to, nor anything in it."""
    return await run(session, LeaveAlone(item_id=item_id))


@router.post("/items/{item_id}/bring-up-again", responses=REFUSED)
async def bring_up_again(session: Session, item_id: UUID) -> Written[None]:
    """Take "Leave it alone" back."""
    return await run(session, BringUpAgain(item_id=item_id))
