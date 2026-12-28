"""
`/api/push`: notifications on the asking device (tech §3.12). It subscribes with its browser, then adds itself here.

Only for itself: no route adds or removes another device. Signing one out does (`jess.api.access`).
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.sessions import SESSION_COOKIE, current_session
from jess.api.written import Written
from jess.commands.push.devices import PushDevice, add_push_device, read_push_device, remove_push_device
from shared.push_contract import Subscription

router = APIRouter(tags=["push"])
_NO_VAULT: dict[int | str, dict[str, Any]] = {
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}


@router.get("/push", responses=_NO_VAULT)
async def get_push(session: Session, request: Request) -> PushDevice:
    """The key to subscribe with, and whether this device gets notifications."""
    return await read_push_device(session, request.app.state.secrets, await _device(session, request))


@router.put(
    "/push/device",
    responses=_NO_VAULT
    | {
        HTTPStatus.CONFLICT: {"description": "`push_key_changed`: it subscribed with another key"},
        HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`not_a_push_service`: its address isn't a known one's"},
    },
)
@unlogged
async def add_device(session: Session, request: Request, body: Subscription) -> Written[UUID]:
    """Send notifications to this device. The same again changes nothing."""
    device = await _device(session, request)
    return Written.of(await add_push_device(session, request.app.state.secrets, device, body))


@router.delete("/push/device")
async def remove_device(session: Session, request: Request) -> Written[None]:
    return Written.of(await remove_push_device(session, await _device(session, request)))


async def _device(session: Session, request: Request) -> UUID:
    if (device := await current_session(session, request.cookies.get(SESSION_COOKIE))) is None:
        raise HTTPException(HTTPStatus.UNAUTHORIZED)  # signed out since the guard let it in
    return device
