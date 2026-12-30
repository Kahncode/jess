"""An account's Drive (tech §5.1), if you allowed it at the sign-in."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import files_through
from jess.commands.connections.reading import signed_in
from jess.commands.connections.views import drive_choice, read_row, vault_name
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.db.connection_models import Connection
from jess.db.user import require_user
from jess.providers.files import FilesProvider
from jess.providers.problems import PermissionMissingError, UnreachableError
from shared.drive_contract import KeepDrive
from shared.sign_in_contract import Permission, drive_permissions, lacking


async def tell(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> None:
    """
    Have `secrets` hold to your choice as it is now.

    The row stays locked until the transaction ends, so an older choice never comes after a newer one. After an undo, or
    going back to a time, the next use of the Drive tells it.
    """
    held = select(Connection.id).where(Connection.id == connection_id).with_for_update(read=True)
    await session.execute(held)
    row = await read_row(session, connection_id)
    choice = KeepDrive(user=await require_user(session), connection=vault_name(row), choice=drive_choice(row))
    await client.keep_drive(choice)


async def open_files(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> FilesProvider:
    """Raises a `ProviderError`: `PermissionMissingError` when none of what you chose was allowed at the sign-in."""
    try:
        account = await signed_in(session, client, await read_row(session, connection_id))
        await tell(session, client, connection_id)
    except SecretsUnavailableError, VaultCannotOpenError:
        raise UnreachableError from None
    needed = drive_permissions(drive_choice(await read_row(session, connection_id)))
    if set(lacking(needed, account.granted)) == set(needed):
        raise PermissionMissingError(needed[-1])
    return files_through(client, account)


async def accounts_with_files(session: AsyncSession) -> list[UUID]:
    """Those whose sign-in allows any of it."""
    allowed = Connection.granted.overlap([each.value for each in _ANY])
    return list((await session.execute(select(Connection.id).where(allowed).order_by(Connection.id))).scalars())


_ANY = (Permission.DRIVE_FILES, Permission.DRIVE_MEET, Permission.DRIVE_READ, Permission.DRIVE_WRITE)
