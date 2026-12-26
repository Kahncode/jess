"""
What your contacts and Google Maps know of a place, asked as you type (tech §5.1). Nothing here writes.

A source that can't be read never stops the others, nor an address typed by hand: it says so.
"""

import asyncio
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import contacts_through
from jess.commands.connections.views import vault_name
from jess.commands.places.maps_key import places_with_key
from jess.commands.places.memory import PlaceMemory
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretNotFoundError, SecretsUnavailableError, VaultCannotOpenError
from jess.commands.settings import read_settings
from jess.db.connection_models import Connection
from jess.db.user import require_user
from jess.providers.contacts import Contact
from jess.providers.places import FoundPlace, PlacesProvider, Position, Suggestion
from jess.providers.problems import ClientRefusedError, NotSignedInError, ProviderError
from shared.core.logging import get_logger
from shared.sign_in_contract import Permission


class ContactAddress(BaseModel):
    """One postal address of a contact."""

    # At their provider
    ref: str
    name: str
    address: str


class ContactsFound(BaseModel):
    found: list[ContactAddress] = []
    # An account's contacts couldn't be read, so some may be missing
    unread: bool = False


class MapsState(StrEnum):
    WORKED = "worked"
    NO_KEY = "no_key"
    # The key no longer works: its setup's test says why
    KEY_REFUSED = "key_refused"
    NO_ANSWER = "no_answer"


class SuggestedPlace(BaseModel):
    ref: str
    name: str
    address: str
    kind: str | None
    # From home, when Google Maps knows where it is
    meters_from_home: int | None


class PlacesFound(BaseModel):
    state: MapsState
    found: list[SuggestedPlace] = []


async def find_contacts(session: AsyncSession, client: SecretsClient, typed: str) -> ContactsFound:
    """
    The addresses of the contacts of every account whose name begins so. Those with none aren't listed.

    Nothing typed gets the accounts ready for a search.
    """
    query = select(Connection).where(Connection.granted.contains([Permission.CONTACTS_READ.value]))
    names = [vault_name(row) for row in (await session.execute(query.order_by(Connection.id))).scalars()]
    user = await require_user(session)
    answers = await asyncio.gather(*(_contacts_of(client, user, name, typed) for name in names))
    found = [
        ContactAddress(ref=contact.external_id, name=contact.name, address=address)
        for contacts in answers
        for contact in contacts or ()
        for address in contact.addresses
    ]
    return ContactsFound(found=found, unread=None in answers)


async def _contacts_of(client: SecretsClient, user: UUID, connection: str, typed: str) -> tuple[Contact, ...] | None:
    try:
        account = await client.signed_in_account(user, connection)
        return await contacts_through(client, account).find(typed)
    except (ProviderError, SecretNotFoundError, SecretsUnavailableError, VaultCannotOpenError) as error:
        get_logger().warning("Contacts couldn't be read", connection=connection, error=type(error).__name__)
        return None


async def suggest_places(  # noqa: PLR0913, PLR0917 - whom to ask, and what
    session: AsyncSession, client: SecretsClient, memory: PlaceMemory, typed: str, lookup: UUID, now: datetime
) -> PlacesFound:
    """`lookup`: the same for all that is typed until a place is chosen, then a new one."""
    places = await places_with_key(session, client)
    if places is None:
        return PlacesFound(state=MapsState.NO_KEY)
    if not typed:
        return PlacesFound(state=MapsState.WORKED)
    settings = await read_settings(session)
    near = await _home(memory, places, settings.home_place, now) if settings.home_place else None
    try:
        found = await places.suggest(typed, lookup, near=near, language=settings.locale)
    except NotSignedInError:
        return PlacesFound(state=MapsState.NO_KEY)
    except ClientRefusedError:
        return PlacesFound(state=MapsState.KEY_REFUSED)
    except ProviderError:
        return PlacesFound(state=MapsState.NO_ANSWER)
    return PlacesFound(state=MapsState.WORKED, found=[_suggested(each) for each in found])


def _suggested(found: Suggestion) -> SuggestedPlace:
    return SuggestedPlace(
        ref=found.external_id, name=found.name, address=found.address, kind=found.kind, meters_from_home=found.meters
    )


async def place_now(  # noqa: PLR0913, PLR0917 - whom to ask, and what
    session: AsyncSession,
    client: SecretsClient,
    memory: PlaceMemory,
    ref: str,
    now: datetime,
    lookup: UUID | None = None,
) -> FoundPlace | None:
    """What Google Maps calls a place of its own, and its address: to show, never to store. None when it can't say."""
    places = await places_with_key(session, client)
    if places is None:
        return None
    try:
        return await memory.shown(places, ref, (await read_settings(session)).locale, now, lookup)
    except ProviderError:
        return None


async def locate_home(
    session: AsyncSession, client: SecretsClient, memory: PlaceMemory, address: str, now: datetime
) -> Position | None:
    """None when Google Maps doesn't know it, or doesn't answer."""
    places = await places_with_key(session, client)
    return await _home(memory, places, address, now) if places else None


async def _home(memory: PlaceMemory, places: PlacesProvider, address: str, now: datetime) -> Position | None:
    try:
        return await memory.at_address(places, address, now)
    except ProviderError:
        return None
