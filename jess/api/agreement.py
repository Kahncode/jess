"""`/api/agreement`: what you write for Jess to read in every conversation (tech §2.6): the soul file."""

from http import HTTPStatus
from typing import Any

from fastapi import APIRouter

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.agreement.soul import SaveSoul, SoulView, read_soul

router = APIRouter(prefix="/agreement", tags=["agreement"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "`body_changed`: saved elsewhere since, with both versions"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`too_long`: over its cap, with its `length` and the `cap`"},
}


@router.get("/soul")
@unlogged
async def get_soul(session: Session) -> SoulView:
    """The soul file, empty until you write one, with the revision a save starts from and the most it holds."""
    return await read_soul(session)


@router.put("/soul", responses=_REFUSED)
@unlogged
async def save_soul(session: Session, body: SaveSoul) -> Written[SoulView]:
    return Written.of(await execute(session, body, actor=Actor.YOU))
