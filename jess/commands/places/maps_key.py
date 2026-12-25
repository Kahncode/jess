"""
The Google Maps key (tech §5.1): its use through the broker, and its test call when it was lost.

`secrets` tests a key before it saves it, and alone says where it may go (`jess_secrets.google.maps`).
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import BrokerLink
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView
from jess.commands.secrets.reconnect import register_test
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from jess.providers.places import PlacesProvider
from jess.providers.registry import places_of, routes_of
from jess.providers.routes import RoutesProvider
from shared.maps_contract import KEY_HEADER, MAPS_CONNECTION
from shared.secrets_contract import Kind


async def places_with_key(session: AsyncSession, client: SecretsClient) -> PlacesProvider | None:
    """What looks places up, None without a key, or while the vault has lost it."""
    link = await _link(session, client)
    return places_of(link) if link else None


async def routes_with_key(session: AsyncSession, client: SecretsClient) -> RoutesProvider | None:
    """What knows how long a trip takes, None as for the places."""
    link = await _link(session, client)
    return routes_of(link) if link else None


async def maps_key_id(session: AsyncSession) -> UUID | None:
    """The key in use, None without one."""
    held = SecretRow.missing_since.is_(None) | SecretRow.back_at.is_not(None)
    query = select(SecretRow.id).where(SecretRow.kind == Kind.MAPS_KEY, held).order_by(SecretRow.id.desc()).limit(1)
    return (await session.execute(query)).scalar_one_or_none()


async def _link(session: AsyncSession, client: SecretsClient) -> BrokerLink | None:
    if (secret_id := await maps_key_id(session)) is None:
        return None
    return BrokerLink(client, await require_user(session), MAPS_CONNECTION, secret_id, KEY_HEADER)


async def key_works(client: SecretsClient, user: UUID, secret: SecretView) -> bool:
    """The test call: `secrets` saves the key only once it passed its test, so the one it holds works."""
    return any(each.id == secret.id for each in await client.held(user))


register_test(MAPS_CONNECTION, key_works)
