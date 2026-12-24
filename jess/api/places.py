"""
`/api/places`: what to choose from when you say where an item happens (features §3), and the Google Maps key's setup.

The searches only read, and the request log keeps neither what was typed nor what was found: of your contacts, only
what you pick is written anywhere (`PUT /api/items/{id}/place`).
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, StringConstraints

from jess.api.dependencies import Session
from jess.api.secrets import SecureField
from jess.commands.places.lookup import ContactsFound, Home, PlacesFound, find_contacts, suggest_places
from jess.commands.places.views import PlaceView, used_places
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.reconnect import lost_secret
from jess.commands.settings import read_settings
from jess.db.user import require_user
from shared.core.logging import keep_out_of_log
from shared.maps_contract import MAPS_CONNECTION

_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}
router = APIRouter(prefix="/places", tags=["places"], dependencies=[Depends(keep_out_of_log)])
Typed = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200), Query(alias="q")]


class YourPlaces(BaseModel):
    # Home's address, as Settings has it
    home: str | None
    used: list[PlaceView]


def _client(request: Request) -> SecretsClient:
    return request.app.state.secrets


def home_of(request: Request) -> Home:
    return request.app.state.home


@router.get("")
async def get_places(session: Session, typed: Typed = "") -> YourPlaces:
    """Home, and a few of the places you used: those that hold what is typed first."""
    return YourPlaces(home=(await read_settings(session)).home_place, used=await used_places(session, typed))


@router.get("/contacts")
async def get_contacts(request: Request, session: Session, typed: Typed = "") -> ContactsFound:
    """Your contacts' addresses, by name. Ask once with nothing typed, so the accounts are ready."""
    return await find_contacts(session, _client(request), typed)


@router.get("/found")
async def get_found(request: Request, session: Session, lookup: UUID, typed: Typed = "") -> PlacesFound:
    """Google Maps' suggestions. `lookup`: the same until a place is chosen, as Google bills them together."""
    return await suggest_places(session, _client(request), home_of(request), typed, lookup)


@router.post("/maps-key/fields", responses=_REFUSED)
async def open_maps_key_field(request: Request, session: Session) -> SecureField:
    """
    Open a secure field for the Google Maps key.

    It is tested before it is saved, in place of the one there was: one that fails answers `maps_key_refused`, with the
    `test`. One the vault lost comes back this way.
    """
    lost = await lost_secret(session, MAPS_CONNECTION)
    return SecureField.of(await _client(request).open_maps_key_field(await require_user(session), lost))
