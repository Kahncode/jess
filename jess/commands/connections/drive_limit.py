"""Telling `secrets` what you let Jess see in an account's Drive, and where your projects keep their files (tech §5.1)."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import drive_choice, read_row, vault_name
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.project_drive_models import DriveFolder
from jess.db.user import require_user
from shared.drive_contract import KeepDrive


async def tell(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> None:
    """
    Have `secrets` hold to your choice as it is now.

    The row stays locked until the transaction ends, so an older choice never comes after a newer one. After an undo, or
    going back to a time, the next use of the Drive tells it.
    """
    held = select(Connection.id).where(Connection.id == connection_id).with_for_update(read=True)
    await session.execute(held)
    row = await read_row(session, connection_id)
    choice = KeepDrive(
        user=await require_user(session),
        connection=vault_name(row),
        choice=drive_choice(row),
        projects=await _yours(session, row),
    )
    await client.keep_drive(choice)


async def _yours(session: AsyncSession, row: Connection) -> tuple[str, ...]:
    """The folders of yours in it that projects keep their files in."""
    query = select(DriveFolder.folder_id).where(DriveFolder.account_id == row.account_id, DriveFolder.yours)
    return tuple((await session.execute(query.order_by(DriveFolder.id))).scalars())
