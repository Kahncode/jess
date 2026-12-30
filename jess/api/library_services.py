"""`/api/library/services`: taking back a service that scripts may reach (D167). The list is shown in Settings later."""

from http import HTTPStatus

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.library.services import TakeBackHost
from shared.secrets_contract import Host

router = APIRouter(prefix="/library/services", tags=["library"])


class HostTaken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: Host


@router.post(
    "/take-back",
    responses={
        HTTPStatus.NOT_FOUND: {"description": "Scripts aren't allowed to reach it"},
        HTTPStatus.CONFLICT: {"description": "A saved key is for it, which allows it: delete the key"},
    },
)
async def take_back(session: Session, taken: HostTaken) -> Written[list[str]]:
    """Its value is the scripts that stop, as they need it."""
    return Written.of(await execute(session, TakeBackHost(host=taken.host), actor=Actor.YOU))
