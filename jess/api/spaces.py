"""`/api/spaces`: list, create, rename, pause and remove spaces (features §4, §9)."""

from datetime import date
from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.items.structure import MoveSpaceContents
from jess.commands.pauses import PauseSpace, ResumeSpace
from jess.commands.spaces import (
    CreateSpace,
    RemoveSpace,
    RenameSpace,
    SpaceListed,
    SpaceName,
    SpaceView,
    list_spaces,
)

router = APIRouter(prefix="/spaces", tags=["spaces"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such space"},
    HTTPStatus.CONFLICT: {"description": "Refused"},
}


class SpaceName_(BaseModel):
    name: SpaceName


class Destination(BaseModel):
    to_space_id: UUID


class Until(BaseModel):
    # Paused until this day starts at home; None: until resumed
    until: date | None = None


@router.get("")
async def get_spaces(session: Session) -> list[SpaceListed]:
    """Every space, oldest first, with how many items of each kind it holds."""
    return await list_spaces(session)


@router.post("", responses=_REFUSED)
async def create_space(session: Session, body: SpaceName_) -> Written[SpaceView]:
    done = await execute(session, CreateSpace(name=body.name), actor=Actor.YOU)
    return Written.of(done)


@router.patch("/{space_id}", responses=_REFUSED)
async def rename_space(session: Session, space_id: UUID, body: SpaceName_) -> Written[SpaceView]:
    done = await execute(session, RenameSpace(space_id=space_id, name=body.name), actor=Actor.YOU)
    return Written.of(done)


@router.post("/{space_id}/move-everything", responses=_REFUSED)
async def move_everything(session: Session, space_id: UUID, body: Destination) -> Written[int]:
    """Move every item of the space, finished and dropped ones included, to another: how many moved."""
    command = MoveSpaceContents(from_space_id=space_id, to_space_id=body.to_space_id)
    done = await execute(session, command, actor=Actor.YOU)
    return Written.of(done)


@router.post("/{space_id}/pause", responses=_REFUSED)
async def pause_space(session: Session, space_id: UUID, body: Until) -> Written[None]:
    """Pause its routines, conditions and follow-ups, until a day or until resumed. Your reminders still come."""
    return Written.of(await execute(session, PauseSpace(space_id=space_id, until=body.until), actor=Actor.YOU))


@router.post("/{space_id}/resume", responses=_REFUSED)
async def resume_space(session: Session, space_id: UUID) -> Written[None]:
    return Written.of(await execute(session, ResumeSpace(space_id=space_id), actor=Actor.YOU))


@router.delete("/{space_id}", responses=_REFUSED)
async def remove_space(session: Session, space_id: UUID, move_to: UUID | None = None) -> Written[None]:
    """
    Remove a space; with `move_to`, after moving every item in it to that space, in one change set.

    Refused with 409 `space_not_empty` while anything is still in it, and 409 `last_space` for the only one.
    """
    done = await execute(session, RemoveSpace(space_id=space_id, move_to_space_id=move_to), actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, summary=done.summary, value=None)
