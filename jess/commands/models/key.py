"""
OpenRouter's key (tech §4.3, §6.1): a secret of no connection, which only ever goes to OpenRouter's host.

Unlike the Google Maps key it is tested once saved, by one request through the broker that says whether the service
takes it: the same test ticks it off the reconnect checklist.
"""

from http import HTTPStatus
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView, read_secret
from jess.commands.secrets.reconnect import KeyRefusedError, lost_secret, needs_secret, register_test, try_secret
from jess.commands.secrets.refusals import NoAnswerError, SecretNotFoundError
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from shared.forward_contract import ForwardRequest, ForwardResponse
from shared.models_contract import MODELS_CONNECTION, MODELS_HOST
from shared.secrets_contract import Kind, OpenedField, SecretDetails

API = f"https://{MODELS_HOST}/api/v1"
NEEDS_KEY = needs_secret(MODELS_CONNECTION, "the OpenRouter key")
_DETAILS = SecretDetails(
    name="OpenRouter key",
    purpose="For my models",
    kind=Kind.API_KEY,
    connection=MODELS_CONNECTION,
    standalone=True,
    allowed_hosts=[MODELS_HOST],
    get_again="OpenRouter, Keys, Create key",
)
_HELD = SecretRow.missing_since.is_(None) | SecretRow.back_at.is_not(None)


async def models_key(session: AsyncSession) -> UUID | None:
    """The key in use; None without one, or while the vault has lost it."""
    ours = (SecretRow.connection == MODELS_CONNECTION) & (SecretRow.kind == Kind.API_KEY)
    query = select(SecretRow.id).where(ours, _HELD).order_by(SecretRow.id.desc()).limit(1)
    return (await session.execute(query)).scalar_one_or_none()


async def open_key_field(session: AsyncSession, client: SecretsClient) -> OpenedField:
    """A secure field for the key: in place of the one there is, or of the one the vault lost."""
    user = await require_user(session)
    if (held := await models_key(session)) is not None:
        return await client.open_replacement(user, held, None)
    return await client.open_field(user, _DETAILS, await lost_secret(session, MODELS_CONNECTION))


async def ask_provider(client: SecretsClient, user: UUID, secret_id: UUID, path: str) -> ForwardResponse:
    """Read something of OpenRouter's, whole, with the key."""
    request = ForwardRequest(
        user=user, connection=MODELS_CONNECTION, secret_id=secret_id, method="GET", url=f"{API}{path}"
    )
    return await client.forward(request)


async def key_works(client: SecretsClient, user: UUID, secret: SecretView) -> bool:
    """The test call: OpenRouter says what the key may do, and nothing is spent."""
    answer = await ask_provider(client, user, secret.id, "/key")
    if answer.status in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
        return False
    if answer.status != HTTPStatus.OK:
        raise NoAnswerError
    return True


register_test(MODELS_CONNECTION, key_works)


async def try_key(session: AsyncSession, client: SecretsClient) -> SecretView:
    """Try the key now. KeyRefusedError: OpenRouter doesn't take it; SecretNotFoundError: there is none."""
    if (held := await models_key(session)) is None:
        if (lost := await lost_secret(session, MODELS_CONNECTION)) is None:
            raise SecretNotFoundError
        return await try_secret(session, client, lost)
    secret = await read_secret(session, held)
    if not await key_works(client, await require_user(session), secret):
        raise KeyRefusedError
    return secret
