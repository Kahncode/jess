"""
Signing in (tech §1.9): a setup code or a passkey signs in; a signed-in device manages devices and passkeys.

A setup code creates a passkey, a passkey signs in, and a signed-in device lists its devices and passkeys, signs out
any of them, adds a passkey, removes one, and signs out.

Only the five routes that come before a session are `@public`: the options and the answer of signing in and of a
setup code, and whether the instance is fresh, so the app opens the onboarding's first step. They answer a refusal without raising, so what they wrote still commits: the challenge they used, and a
wrong setup code's try. Registering the first passkey creates the instance's user.
"""

from base64 import urlsafe_b64encode
from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import JSONResponse, Response

from jess.access import devices, passkeys
from jess.access.devices import DeviceReport, DeviceView, PasskeyView
from jess.access.passkeys import Ceremony, Purpose, RelyingParty
from jess.access.setup_codes import Redeemed, instance_is_fresh, redeem
from jess.api.dependencies import Session
from jess.api.guard import public
from jess.api.sessions import (
    SESSION_COOKIE,
    clear_session_cookie,
    create_session,
    current_session,
    end_session,
    set_session_cookie,
)
from jess.api.written import Written
from jess.commands import Actor, CommandError, execute
from jess.commands.scheduling.starting import StartScheduling
from jess.commands.secrets.client import SecretsClient
from jess.db.user import create_user, require_user, set_user
from shared.approval_contract import NewPasskey as TrustedPasskey
from shared.core.logging import get_logger

router = APIRouter(tags=["access"])
_REFUSALS: dict[int | str, dict[str, Any]] = {
    HTTPStatus.BAD_REQUEST: {"description": "Refused: `passkey_refused`, `setup_code_refused` or `setup_code_locked`"},
    HTTPStatus.UNAUTHORIZED: {"description": "Refused: `passkey_refused`"},
}
# A typed code is short; anything longer is refused before it reaches the database
SetupCodeText = Annotated[str, Field(min_length=1, max_length=32)]


class CeremonyView(BaseModel):
    """The challenge's id, to send back with the answer, and the options for `navigator.credentials`."""

    challenge_id: UUID
    options: dict[str, Any]


class SignInRequest(BaseModel):
    # The browser offers a passkey on another device, such as a phone, by a QR code
    other_device: bool = False


class PasskeyAnswer(BaseModel):
    challenge_id: UUID
    # The browser's `PublicKeyCredential`, as JSON
    credential: dict[str, Any]


class SetupAnswer(PasskeyAnswer):
    setup_code: SetupCodeText


class SetupState(BaseModel):
    # No setup code has created the instance's user yet
    fresh: bool


class PasskeyRefusedError(CommandError):
    status = HTTPStatus.BAD_REQUEST
    code = "passkey_refused"

    def __init__(self) -> None:
        super().__init__("The passkey's answer was refused: try again")


def _relying_party(request: Request) -> RelyingParty:
    return RelyingParty.of(request.app.state.settings.web)


def _view(ceremony: Ceremony) -> CeremonyView:
    return CeremonyView(challenge_id=ceremony.challenge_id, options=ceremony.options)


def _refused(status: HTTPStatus, error: str, detail: str) -> JSONResponse:
    return JSONResponse({"error": error, "detail": detail}, status_code=status)


async def _new_passkey(
    session: AsyncSession, request: Request, body: PasskeyAnswer, purpose: Purpose
) -> passkeys.NewPasskey | None:
    challenge = await passkeys.take_challenge(session, body.challenge_id, purpose)
    return (
        None if challenge is None else passkeys.check_new_passkey(_relying_party(request), challenge, body.credential)
    )


async def _report(session: AsyncSession, request: Request, new: passkeys.NewPasskey) -> None:
    """
    Tell `secrets` of a new passkey: it may confirm going back to a time if the server asked for it (D76).

    Without its vault, the passkey still signs in: another setup code makes one that confirms.
    """
    client: SecretsClient = request.app.state.secrets
    user = await require_user(session)
    try:
        await client.trust_passkey(
            TrustedPasskey(
                user=user,
                credential_id=urlsafe_b64encode(new.credential_id),
                public_key=urlsafe_b64encode(new.public_key),
            )
        )
    except CommandError as error:
        get_logger().warning("The new passkey can't confirm going back to a time", error=error.code)


async def _signed_in(session: AsyncSession, request: Request, passkey_id: UUID) -> Response:
    token = await create_session(session, passkey_id, request.headers.get("user-agent"))
    response = JSONResponse({"signed_in": True})
    set_session_cookie(response, token)
    return response


@router.post("/sign-in/options")
@public
async def sign_in_options(session: Session, request: Request, body: SignInRequest) -> CeremonyView:
    return _view(await passkeys.request_options(session, _relying_party(request), other_device=body.other_device))


@router.post("/sign-in", responses=_REFUSALS)
@public
async def sign_in(session: Session, request: Request, body: PasskeyAnswer) -> Response:
    """Sign in with a passkey: the session cookie, or 401 `passkey_refused`."""
    rp = _relying_party(request)
    challenge = await passkeys.take_challenge(session, body.challenge_id, Purpose.SIGN_IN)
    passkey_id = None if challenge is None else await passkeys.sign_in(session, rp, challenge, body.credential)
    if passkey_id is None:
        return _refused(HTTPStatus.UNAUTHORIZED, "passkey_refused", "I couldn't sign you in with that passkey")
    return await _signed_in(session, request, passkey_id)


@router.get("/setup")
@public
async def get_setup(session: Session) -> SetupState:
    """Whether the instance is fresh: then signing in is the onboarding's first step, with the setup code."""
    return SetupState(fresh=await instance_is_fresh(session))


@router.post("/setup/options")
@public
async def setup_options(session: Session, request: Request) -> CeremonyView:
    return _view(await passkeys.creation_options(session, _relying_party(request), Purpose.SETUP))


@router.post("/setup", responses=_REFUSALS)
@public
async def set_up(session: Session, request: Request, body: SetupAnswer) -> Response:
    """
    Create a passkey with a setup code, and sign in with it. The first one creates the user.

    The passkey's answer is checked first, so a refused one costs the code nothing; then the code, whose wrong try
    counts.
    """
    new = await _new_passkey(session, request, body, Purpose.SETUP)
    if new is None:
        return _refused(HTTPStatus.BAD_REQUEST, "passkey_refused", "No passkey was created: try again")
    redeemed, user_id = await redeem(session, body.setup_code)
    if redeemed is Redeemed.LOCKED:
        return _refused(HTTPStatus.BAD_REQUEST, "setup_code_locked", "Five wrong codes: run the command for a new one")
    if redeemed is Redeemed.REFUSED:
        detail = "That code is wrong, used or more than 15 minutes old"
        return _refused(HTTPStatus.BAD_REQUEST, "setup_code_refused", detail)
    if user_id is None:
        await create_user(session)
        await execute(session, StartScheduling(), actor=Actor.SYSTEM)
    else:
        await set_user(session, user_id)
    passkey_id = await passkeys.store_passkey(session, new, used=True)
    await _report(session, request, new)
    return await _signed_in(session, request, passkey_id)


@router.post("/sign-out")
async def sign_out(session: Session, request: Request, response: Response) -> Written[None]:
    """End this device's session on the server, and its cookie."""
    await end_session(session, request.cookies.get(SESSION_COOKIE))
    clear_session_cookie(response)
    return Written(change_set_id=None, value=None)


@router.get("/session")
async def get_session(session: Session, request: Request) -> DeviceView:
    """The asking device's session: answers 401 once it is signed out."""
    current = await current_session(session, request.cookies.get(SESSION_COOKIE))
    return next(device for device in await devices.list_devices(session, current) if device.current)


@router.put("/session")
async def report_session(session: Session, request: Request, body: DeviceReport) -> Written[None]:
    """What the app says of the asking device, for its name in the list: told when it opens, once signed in."""
    await devices.report_device(session, await current_session(session, request.cookies.get(SESSION_COOKIE)), body)
    return Written(change_set_id=None, value=None)


@router.get("/devices")
async def get_devices(session: Session, request: Request) -> list[DeviceView]:
    current = await current_session(session, request.cookies.get(SESSION_COOKIE))
    return await devices.list_devices(session, current)


@router.delete("/devices/{device_id}", responses={HTTPStatus.NOT_FOUND: {"description": "No such device"}})
async def sign_out_device(session: Session, request: Request, response: Response, device_id: UUID) -> Written[None]:
    """Sign out a device, this one or another: its session ends at once, on the server."""
    await devices.sign_out_device(session, device_id)
    if await current_session(session, request.cookies.get(SESSION_COOKIE)) is None:
        clear_session_cookie(response)
    return Written(change_set_id=None, value=None)


@router.get("/passkeys")
async def get_passkeys(session: Session) -> list[PasskeyView]:
    return await devices.list_passkeys(session)


@router.post("/passkeys/options")
async def add_passkey_options(session: Session, request: Request) -> Written[CeremonyView]:
    ceremony = await passkeys.creation_options(session, _relying_party(request), Purpose.ADD)
    return Written(change_set_id=None, value=_view(ceremony))


@router.post("/passkeys", responses=_REFUSALS)
async def add_passkey(session: Session, request: Request, body: PasskeyAnswer) -> Written[UUID]:
    """Add a passkey while signed in, such as a phone's or a security key. Its id, or 400 `passkey_refused`."""
    new = await _new_passkey(session, request, body, Purpose.ADD)
    if new is None:
        raise PasskeyRefusedError
    passkey_id = await passkeys.store_passkey(session, new, used=False)
    await _report(session, request, new)
    return Written(change_set_id=None, value=passkey_id)


@router.delete(
    "/passkeys/{passkey_id}",
    responses={
        HTTPStatus.NOT_FOUND: {"description": "No such passkey"},
        HTTPStatus.CONFLICT: {"description": "The last one"},
    },
)
async def remove_passkey(session: Session, request: Request, response: Response, passkey_id: UUID) -> Written[None]:
    """Remove a passkey, signing out the devices that used it, this one included. 409 `last_passkey` for the last."""
    token = request.cookies.get(SESSION_COOKIE)
    await devices.remove_passkey(session, passkey_id)
    if await current_session(session, token) is None:
        clear_session_cookie(response)
    return Written(change_set_id=None, value=None)
