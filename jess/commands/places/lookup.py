"""
What your contacts and Google Maps know of a place, asked as you type (tech §5.1). Nothing here writes.

A source that can't be read never stops the others, nor an address typed by hand: it says so.
"""

import asyncio
import uuid
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import contacts_through
from jess.commands.connections.views import vault_name
from jess.commands.places.maps_key import places_with_key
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


class Home:
    """Where home is, for this process: looked up once for each address, and stored only when you pick home."""

    def __init__(self) -> None:
        self._known: dict[str, Position | None] = {}

    async def position(self, places: PlacesProvider, address: str) -> Position | None:
        """None when Google Maps doesn't know it, or doesn't answer: it is asked again next time then."""
        if address in self._known:
            return self._known[address]
        lookup = uuid.uuid4()
        try:
            first = next(iter(await places.suggest(address, lookup)), None)
            position = await places.locate(first.external_id, lookup) if first else None
        except ProviderError:
            return None
        self._known = {address: position}
        return position


async def suggest_places(
    session: AsyncSession, client: SecretsClient, home: Home, typed: str, lookup: UUID
) -> PlacesFound:
    """`lookup`: the same for all that is typed until a place is chosen, then a new one."""
    places = await places_with_key(session, client)
    if places is None:
        return PlacesFound(state=MapsState.NO_KEY)
    if not typed:
        return PlacesFound(state=MapsState.WORKED)
    settings = await read_settings(session)
    near = await home.position(places, settings.home_place) if settings.home_place else None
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


async def find_place(session: AsyncSession, client: SecretsClient, ref: str, lookup: UUID) -> FoundPlace | None:
    """The whole address and the position of a suggestion you picked. None when Google Maps can't say."""
    places = await places_with_key(session, client)
    if places is None:
        return None
    try:
        return await places.find(ref, lookup, language=(await read_settings(session)).locale)
    except ProviderError:
        return None


async def locate_home(session: AsyncSession, client: SecretsClient, home: Home, address: str) -> Position | None:
    places = await places_with_key(session, client)
    return await home.position(places, address) if places else None
