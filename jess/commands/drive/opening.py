"""An account's Drive (tech §5.1), if you allowed it at the sign-in."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import files_through
from jess.commands.connections.drive_limit import tell
from jess.commands.connections.reading import signed_in
from jess.commands.connections.views import drive_choice, read_row
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.db.connection_models import Connection
from jess.providers.files import FilesProvider
from jess.providers.problems import PermissionMissingError, UnreachableError
from shared.sign_in_contract import Permission, drive_permissions, lacking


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
