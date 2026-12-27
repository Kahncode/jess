"""An account's mail (tech §5.1), if you turned it on and allowed it at the sign-in."""

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import mail_through
from jess.commands.connections.reading import signed_in
from jess.commands.connections.views import mail_choice, read_row
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.db.mail_models import MailLabelRow
from jess.providers.mail import MailProvider
from jess.providers.problems import PermissionMissingError, UnreachableError
from shared.mail_contract import MailLabel
from shared.sign_in_contract import Permission, SignedInAccount

_LOCK = "hashtextextended('mail:' || :id, 0)"
_LOOK_BACK = "hashtextextended('look_back:' || :id, 0)"


async def wait_for_mail(session: AsyncSession, connection_id: UUID) -> None:
    """
    Hold the mailbox's reads until the transaction ends.

    Before the transaction writes anything of the account: a read under way holds this, and may write it too.
    """
    await session.execute(text(f"SELECT pg_advisory_xact_lock({_LOCK})"), {"id": str(connection_id)})


async def hold_mail(session: AsyncSession, connection_id: UUID) -> bool:
    """As `wait_for_mail`, without waiting: whether it was free."""
    query = text(f"SELECT pg_try_advisory_xact_lock({_LOCK})")
    return bool((await session.execute(query, {"id": str(connection_id)})).scalar_one())


async def wait_for_look_back(session: AsyncSession, connection_id: UUID) -> None:
    """Hold the reading of what you sent before (`jess.commands.people.looking_back`), as `wait_for_mail` does the mailbox's."""
    await session.execute(text(f"SELECT pg_advisory_xact_lock({_LOOK_BACK})"), {"id": str(connection_id)})


async def hold_look_back(session: AsyncSession, connection_id: UUID) -> bool:
    query = text(f"SELECT pg_try_advisory_xact_lock({_LOOK_BACK})")
    return bool((await session.execute(query, {"id": str(connection_id)})).scalar_one())


async def open_mail(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, needs: Permission = Permission.MAIL_READ
) -> MailProvider:
    """
    The mailbox, which says which of Jess's labels an email has. Raises a `ProviderError`.

    `needs`: what it is opened for. `PermissionMissingError` when you turned that off, or left it out at the sign-in.
    """
    account = await signed_in_for(session, client, connection_id, needs)
    return mail_through(client, account, await known_labels(session, connection_id))


async def signed_in_for(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, needs: Permission
) -> SignedInAccount:
    row = await read_row(session, connection_id)
    try:
        account = await signed_in(session, client, row)
    except SecretsUnavailableError, VaultCannotOpenError:
        raise UnreachableError from None
    # The sign-in may still allow what you turned off since
    if needs not in mail_choice(row).permissions() or needs not in account.granted:
        raise PermissionMissingError(needs)
    return account


async def known_labels(session: AsyncSession, connection_id: UUID) -> dict[MailLabel, str]:
    query = select(MailLabelRow.label, MailLabelRow.external_id).where(MailLabelRow.connection_id == connection_id)
    return {MailLabel(label): external_id for label, external_id in (await session.execute(query)).all()}
