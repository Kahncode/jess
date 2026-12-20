"""`/api/spaces`: list, create, rename and remove spaces (features §4)."""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.items.structure import MoveSpaceContents
from jess.commands.spaces import CreateSpace, RemoveSpace, RenameSpace, SpaceName, SpaceView, list_spaces

router = APIRouter(prefix="/spaces", tags=["spaces"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such space"},
    HTTPStatus.CONFLICT: {"description": "Refused"},
}


class SpaceName_(BaseModel):
    name: SpaceName


class Destination(BaseModel):
    to_space_id: UUID


@router.get("")
async def get_spaces(session: Session) -> list[SpaceView]:
    return await list_spaces(session)


@router.post("", responses=_REFUSED)
async def create_space(session: Session, body: SpaceName_) -> Written[SpaceView]:
    done = await execute(session, CreateSpace(name=body.name), actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=done.value)


@router.patch("/{space_id}", responses=_REFUSED)
async def rename_space(session: Session, space_id: UUID, body: SpaceName_) -> Written[SpaceView]:
    done = await execute(session, RenameSpace(space_id=space_id, name=body.name), actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=done.value)


@router.post("/{space_id}/move-everything", responses=_REFUSED)
async def move_everything(session: Session, space_id: UUID, body: Destination) -> Written[int]:
    """Move every item of the space, finished and dropped ones included, to another: how many moved."""
    command = MoveSpaceContents(from_space_id=space_id, to_space_id=body.to_space_id)
    done = await execute(session, command, actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=done.value)


@router.delete("/{space_id}", responses=_REFUSED)
async def remove_space(session: Session, space_id: UUID) -> Written[None]:
    """Refused with 409 `space_not_empty` while anything is in the space."""
    done = await execute(session, RemoveSpace(space_id=space_id), actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, value=None)
