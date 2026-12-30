"""`/api/library/kept`: a script or a shared module you keep as it is (tech §4.6): pinned, locked, or neither."""

from http import HTTPStatus

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.library.locking import KeepAsIs

router = APIRouter(prefix="/library/kept", tags=["library"])


class KeptAsItIs(BaseModel):
    # As it is in the library: `library/scripts/total.py`
    path: str
    # The weekly upkeep leaves it alone
    pinned: bool = False
    # You alone change it
    locked: bool = False


@router.put("", responses={HTTPStatus.NOT_FOUND: {"description": "No such script or shared module"}})
async def keep_as_it_is(session: Session, body: KeptAsItIs) -> Written[None]:
    command = KeepAsIs(path=body.path, pinned=body.pinned, locked=body.locked)
    return Written.of(await execute(session, command, actor=Actor.YOU))
