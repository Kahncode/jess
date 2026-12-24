"""
Signing in to an account (tech §5.1): `secrets` does it, and this passes on what goes in and records what came of it.

The app's client ID and secret go through a secure field, unread (D66). The redirect's code goes to `secrets` once, and
is never logged or stored here.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.commands import account_label
from jess.commands.connections.views import read_row, vault_name
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from shared.secrets_contract import Kind, OpenedField
from shared.sign_in_contract import AccountRef, OpenClient, StartedSignIn, StartSignIn


async def open_client_field(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> OpenedField:
    row = await read_row(session, connection_id)
    lost = await _lost(session, row, Kind.OAUTH_CLIENT)
    return await client.open_client_field(OpenClient(account=await _account(session, row), id=lost))


async def start_sign_in(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> StartedSignIn:
    """The provider's address to open, for this connection's account alone once it signed in before."""
    row = await read_row(session, connection_id)
    query = select(Connection.account_id).where(
        Connection.provider == row.provider, Connection.id != row.id, Connection.account_id.is_not(None)
    )
    others = [each for each in (await session.execute(query)).scalars() if each is not None]
    asked = StartSignIn(
        account=await _account(session, row),
        expected=row.account_id,
        others=tuple(others),
        token_id=await _lost(session, row, Kind.OAUTH_TOKEN),
    )
    return await client.start_sign_in(asked)


async def _account(session: AsyncSession, row: Connection) -> AccountRef:
    label = account_label(row.provider, row.kind)
    return AccountRef(user=await require_user(session), connection=vault_name(row), label=label, space_id=row.space_id)


async def _lost(session: AsyncSession, row: Connection, kind: Kind) -> UUID | None:
    """The connection's secret of a kind that waits to be back: it comes back under its id."""
    waiting = SecretRow.missing_since.is_not(None) & SecretRow.back_at.is_(None)
    query = select(SecretRow.id).where(SecretRow.connection == vault_name(row), SecretRow.kind == kind, waiting)
    return (await session.execute(query.order_by(SecretRow.id).limit(1))).scalar_one_or_none()
