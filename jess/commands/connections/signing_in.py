"""
Signing in to an account (tech §5.1): `secrets` does it, and this passes on what goes in and records what came of it.

The app's client ID and secret go through a secure field, unread (D66). The redirect's code goes to `secrets` once, and
is never logged or stored here.
"""

import contextlib
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.setup import ChangeAccount, SaveApp
from jess.commands.connections.views import mail_choice, read_row, vault_name
from jess.commands.layer import Actor, execute
from jess.commands.secrets.accounts import account_label
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import SecretNotFoundError
from jess.db.connection_models import Connection
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from jess.providers.problems import OF_THE_SIGN_IN
from shared.secrets_contract import Kind, OpenedField
from shared.sign_in_contract import AccountRef, OpenClient, Permission, StartedSignIn, StartSignIn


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
    token_id = await _lost(session, row, Kind.OAUTH_TOKEN)
    permissions, adds = _to_ask(row, lost=token_id is not None)
    asked = StartSignIn(
        account=await _account(session, row),
        asked=permissions,
        adds=adds,
        expected=row.account_id,
        others=tuple(others),
        token_id=token_id,
    )
    started = await client.start_sign_in(asked)
    await execute(session, SaveApp(connection_id=connection_id, client_id=started.client_id), actor=Actor.YOU)
    return started


def _to_ask(row: Connection, *, lost: bool) -> tuple[tuple[Permission, ...], bool]:
    """
    What to ask for: all that is on, or what is missing alone, added to a sign-in that works (D141).

    A sign-in that allows something you turned off is replaced whole, by one without it.
    """
    on = mail_choice(row).permissions()
    missing = tuple(each for each in on if each not in row.granted)
    works = row.account_id is not None and row.problem not in OF_THE_SIGN_IN and not lost
    if works and row.granted and missing and set(row.granted) <= set(on):
        return missing, True
    return on, False


async def change_account(session: AsyncSession, client: SecretsClient, change: ChangeAccount) -> None:
    """Change what you chose before the first sign-in. Another kind of account needs another app: the old one goes."""
    row = await read_row(session, change.connection_id)
    other_kind = row.kind != change.kind
    await execute(session, change, actor=Actor.YOU)
    if not other_kind:
        return
    query = select(SecretRow.id).where(SecretRow.connection == vault_name(row), SecretRow.kind == Kind.OAUTH_CLIENT)
    for secret_id in (await session.execute(query)).scalars().all():
        with contextlib.suppress(SecretNotFoundError):  # deleted already by a request cut short
            await client.delete(await require_user(session), secret_id)
    await record_secret_events(session, client)


async def _account(session: AsyncSession, row: Connection) -> AccountRef:
    label = account_label(row.provider, row.kind)
    return AccountRef(user=await require_user(session), connection=vault_name(row), label=label, space_id=row.space_id)


async def _lost(session: AsyncSession, row: Connection, kind: Kind) -> UUID | None:
    """The connection's secret of a kind that waits to be back: it comes back under its id."""
    waiting = SecretRow.missing_since.is_not(None) & SecretRow.back_at.is_(None)
    query = select(SecretRow.id).where(SecretRow.connection == vault_name(row), SecretRow.kind == kind, waiting)
    return (await session.execute(query.order_by(SecretRow.id).limit(1))).scalar_one_or_none()
