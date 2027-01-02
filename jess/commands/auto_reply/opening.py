"""An account's automatic reply, if you allowed it at the sign-in: the only way to it."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import auto_reply_through
from jess.commands.mail.opening import signed_in_for
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.providers.auto_reply import AutoReplyProvider
from shared.sign_in_contract import Permission


async def open_auto_reply(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> AutoReplyProvider:
    """Raises a `ProviderError`: `PermissionMissingError` when you turned it off, or left it out at the sign-in."""
    return auto_reply_through(client, await signed_in_for(session, client, connection_id, Permission.MAIL_AUTO_REPLY))


def is_allowed(account: Connection) -> bool:
    return account.mail_auto_reply and Permission.MAIL_AUTO_REPLY.value in account.granted


async def accounts_in(session: AsyncSession, space_id: UUID | None) -> list[Connection]:
    """The signed-in accounts people may write to, of a space or of any: those whose mail Jess uses, if there are some."""
    query = select(Connection).where(Connection.account_id.is_not(None)).order_by(Connection.id)
    if space_id is not None:
        query = query.where(Connection.space_id == space_id)
    found = list((await session.execute(query)).scalars())
    return [each for each in found if each.mail] or found
