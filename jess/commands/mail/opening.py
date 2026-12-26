"""An account's mail (tech §5.1), if you turned it on and allowed it at the sign-in."""

from uuid import UUID

from sqlalchemy import select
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
