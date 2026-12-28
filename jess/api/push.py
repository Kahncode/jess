"""
`/api/push`: notifications on the asking device (tech §3.12). It subscribes with its browser, then adds itself here.

Only for itself: no route adds or removes another device. Signing one out does (`jess.api.access`).
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.sessions import SESSION_COOKIE, current_session
from jess.api.written import Written
from jess.commands.layer import Actor, execute
from jess.commands.push.devices import (
    HideDetails,
    PushDevice,
    add_push_device,
    read_push_device,
    remove_push_device,
    say_in_front,
)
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


class Details(BaseModel):
    hidden: bool


@router.put("/push/details")
async def hide_details(session: Session, request: Request, body: Details) -> Written[None]:
    """Whether this device's notifications say what they are about, or only that something needs you."""
    device = await _device(session, request)
    done = await execute(session, HideDetails(session_id=device, hidden=body.hidden), actor=Actor.YOU)
    return Written.of(done)


class InFront(BaseModel):
    in_front: bool


@router.put("/push/in-front", status_code=HTTPStatus.NO_CONTENT)
async def in_front(session: Session, request: Request, body: InFront) -> None:
    """
    Whether the app is open and focused on this device: notifications then show in it, and no device is pushed.

    Say it every 30 seconds while it is, and at once when it no longer is: it counts for 75 seconds.
    """
    await say_in_front(session, await _device(session, request), in_front=body.in_front)


async def _device(session: Session, request: Request) -> UUID:
    if (device := await current_session(session, request.cookies.get(SESSION_COOKIE))) is None:
        raise HTTPException(HTTPStatus.UNAUTHORIZED)  # signed out since the guard let it in
    return device
