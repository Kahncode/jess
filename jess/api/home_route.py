"""
`/api/home-route`: going out from a computer at your home (features §18b, tech §5.5).

The key of your tailnet, through a secure field; the computers to choose from; the test, which alone turns it on.
"""

from http import HTTPStatus
from ipaddress import IPv4Address
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import USER_STATE
from jess.api.secrets import SecureField
from jess.commands.home_route.state import HomeRouteView, read_home_route, remove_home_route
from jess.commands.secrets.client import SecretsClient
from jess.db.user import require_user
from jess.jobs import Work
from jess.web.home.testing import HomeRouteTest, HomeTest

router = APIRouter(prefix="/home-route", tags=["home route"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault or the sandbox doesn't answer"},
}


class ComputerToTry(BaseModel):
    # In your tailnet, as `computers` has it
    address: IPv4Address


def _client(request: Request) -> SecretsClient:
    return request.app.state.secrets


@router.get("")
async def get_home_route(request: Request, session: Session) -> HomeRouteView:
    return await read_home_route(session, _client(request))


@router.post("/key/fields", responses=_REFUSED)
async def open_home_key_field(request: Request, session: Session) -> SecureField:
    """
    Open a secure field for the key of your tailnet. It is handed over and kept nowhere, so saving it answers null.

    `invalid_value`: it isn't a Tailscale auth key. Whether Tailscale takes it is `problem`'s, a moment later.
    """
    return SecureField.of(await _client(request).open_home_key_field(await require_user(session)))


@router.post("/test", responses=_REFUSED)
async def test_home_route(request: Request, body: ComputerToTry) -> HomeRouteTest:
    """
    Choose this computer and try the route through it, for up to a minute. Passed, it is turned on; failed, off.

    It can't be undone: turn it off instead.
    """
    # In transactions of its own: it waits for the computer, and for sites
    state = request.app.state
    work = Work(state.database, getattr(request.state, USER_STATE))
    return await HomeTest(work, state.secrets, state.settings).run(body.address)


@router.delete("", status_code=HTTPStatus.NO_CONTENT, responses=_REFUSED)
async def turn_off_home_route(request: Request, session: Session) -> None:
    """Turn it off: everything goes out from the server, and Jess leaves your tailnet."""
    await remove_home_route(session, _client(request))
