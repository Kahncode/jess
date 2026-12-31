"""`/api/send-list`: the messages Jess prepared that only you can send (features §13)."""

from http import HTTPStatus
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.briefing.send_list import LeaveSendList, SetSendListTime, to_send
from jess.commands.routines.kinds import NoSettings, PartRow
from jess.commands.routines.rows import list_routines
from jess.commands.routines.schedule import AtTime
from jess.commands.routines.spec import RoutineView, Shipped
from jess.commands.series import clock

router = APIRouter(prefix="/send-list", tags=["send list"])
_NOT_THERE: dict[int | str, dict[str, Any]] = {HTTPStatus.NOT_FOUND: {"description": "Not on the list, or no longer"}}
_NO_WRAP: dict[int | str, dict[str, Any]] = {HTTPStatus.CONFLICT: {"description": "`no_wrap`: you removed the wrap"}}


class SendList(BaseModel):
    # The oldest first: each opens its card, which has the message
    messages: list[PartRow]
    # The check-in of its own, when you gave it a time. None: it is in the evening wrap
    routine: RoutineView | None


class HowItLeaves(BaseModel):
    how: Literal["opened", "skipped"]


class SendListTime(BaseModel):
    # None: in the evening wrap
    at: AtTime | None


@router.get("")
@unlogged
async def get_send_list(session: Session) -> SendList:
    own = next((each for each in await list_routines(session) if each.shipped is Shipped.SEND_LIST), None)
    return SendList(messages=await to_send(session, NoSettings(), clock.now()), routine=own)


@router.post("/{decision_id}/leave", responses=_NOT_THERE)
async def leave_send_list(session: Session, decision_id: UUID, body: HowItLeaves) -> Written[None]:
    """You opened it to send it, or skipped it: it isn't shown again."""
    return Written.of(await execute(session, LeaveSendList(decision_id=decision_id, how=body.how), actor=Actor.YOU))


@router.put("/time", responses=_NO_WRAP)
async def set_send_list_time(session: Session, body: SendListTime) -> Written[RoutineView | None]:
    return Written.of(await execute(session, SetSendListTime(at=body.at), actor=Actor.YOU))
