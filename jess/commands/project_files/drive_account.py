"""
The Drive a project keeps its files in (tech §4.9): which account, and which folder.

The account is that of the project's space, or the only one there is. Its folder is in one named "Jess", both made when
the first file comes, or one of yours that you pointed the project to. What goes wrong is said in `said`, by what to do.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.broker import project_files_through
from jess.commands.connections.drive_limit import tell
from jess.commands.connections.reading import signed_in
from jess.commands.connections.views import drive_choice
from jess.commands.project_files.places import (
    CantKeepError,
    NotAllowedInDriveError,
    OldVersionError,
    PlaceFailedError,
)
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.db.connection_models import Connection
from jess.db.database import through
from jess.db.models import Item
from jess.db.project_drive_models import DriveFolder
from jess.db.user import require_user
from jess.providers.files import FileChangedError, FileTooLargeError, FileUnreadableError
from jess.providers.problems import PermissionMissingError, ProviderError
from jess.providers.project_files import FolderTooLargeError, ProjectFilesProvider, VersionsFullError
from jess.providers.writing import WriteRefusedError
from shared.sign_in_contract import Permission, lacking

_ALLOWS_ANY = (Permission.DRIVE_FILES, Permission.DRIVE_READ, Permission.DRIVE_WRITE)
TOP, _KEY = "Jess", "jess"
TOO_LARGE = "Files in Drive can be 10 MB at most, and this one is larger"
_NAME_LENGTH = 200


@dataclass(frozen=True)
class ProjectDrive:
    files: ProjectFilesProvider
    account: Connection
    # None: Jess makes it with the first file
    folder: str | None
    yours: bool

    @contextmanager
    def said(self) -> Iterator[None]:
        """What a provider refuses or can't do, as what the caller may say."""
        try:
            with problems_of(self.account):
                yield
        except WriteRefusedError as error:
            self.check_writes()
            raise PlaceFailedError(_REFUSED) from error

    def check_writes(self) -> None:
        """Raises when you let Jess only read the folder, one of yours."""
        if self.yours and not drive_choice(self.account).write:
            raise NotAllowedInDriveError(Permission.DRIVE_WRITE, self.account.id, self.account.name)


_REFUSED = "Google or my own rules don't let me write in the project's folder in Drive"


@contextmanager
def problems_of(account: Connection) -> Iterator[None]:
    try:
        yield
    except PermissionMissingError as error:
        raise NotAllowedInDriveError(error.permission, account.id, account.name) from error
    except FileChangedError as error:
        raise OldVersionError(None) from error
    except FileTooLargeError as error:
        raise CantKeepError(TOO_LARGE) from error
    except FileUnreadableError as error:
        words = "This kind of Google file can only be opened in Drive"
        raise CantKeepError(words) from error
    except VersionsFullError as error:
        words = "Google keeps 200 versions of a file for good, and this one has them: save it under another name"
        raise CantKeepError(words) from error
    except FolderTooLargeError as error:
        words = "the project's folder in Drive holds more than I can follow"
        raise PlaceFailedError(words) from error
    except (ProviderError, SecretsUnavailableError, VaultCannotOpenError) as error:
        words = f"Drive isn't answering. Look at {account.name} in Settings, Connections"
        raise PlaceFailedError(words) from error


async def open_drive(session: AsyncSession, project_id: UUID) -> ProjectDrive:
    row = (await session.execute(select(DriveFolder).where(DriveFolder.project_id == project_id))).scalar_one_or_none()
    account = await _account_for(session, project_id, row)
    files = await open_account(session, account, yours=row is not None and row.yours)
    return ProjectDrive(files, account, None if row is None else row.folder_id, row is not None and row.yours)


async def open_account(session: AsyncSession, account: Connection, *, yours: bool) -> ProjectFilesProvider:
    """`yours`: a folder that isn't Jess's, which takes a wider permission."""
    client = through(session)
    if not isinstance(client, SecretsClient):
        msg = "the vault isn't connected"
        raise PlaceFailedError(msg)
    with problems_of(account):
        known = await signed_in(session, client, account)
        needed = Permission.DRIVE_FILES
        if yours:
            needed = Permission.DRIVE_WRITE if drive_choice(account).write else Permission.DRIVE_READ
        if lacking((needed,), known.granted):
            raise PermissionMissingError(needed)
        await tell(session, client, account.id)
        return project_files_through(client, known)


async def accounts(session: AsyncSession) -> list[Connection]:
    query = select(Connection).where(Connection.account_id.is_not(None)).order_by(Connection.created_at, Connection.id)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


def allows_drive(account: Connection) -> bool:
    return not frozenset(account.granted).isdisjoint(each.value for each in _ALLOWS_ANY)


async def _account_for(session: AsyncSession, project_id: UUID, row: DriveFolder | None) -> Connection:
    there = await accounts(session)
    if row is not None:
        if (found := next((each for each in there if each.account_id == row.account_id), None)) is None:
            words = "the Google account they are in was removed. Connect it again in Settings, Connections"
            raise PlaceFailedError(words)
        return found
    if not there:
        words = "no Google account is connected. Connect one in Settings, Connections"
        raise PlaceFailedError(words)
    space_id = (await session.execute(select(Item.space_id).where(Item.id == project_id))).scalar_one_or_none()
    allowed = [each for each in there if allows_drive(each)]
    for some in ([each for each in allowed if each.space_id == space_id], allowed):
        if len(some) == 1:
            return some[0]
    if not allowed:
        raise NotAllowedInDriveError(Permission.DRIVE_FILES, there[0].id, there[0].name)
    words = "there are several Google accounts. Choose the one this project keeps its files in"
    raise PlaceFailedError(words)


async def make_project_folder(session: AsyncSession, project_id: UUID, drive: ProjectDrive) -> str:
    """Its folder in the one named "Jess", each found again when it was made before."""
    account_id = drive.account.account_id or ""
    title = (await session.execute(select(Item.title).where(Item.id == project_id))).scalar_one()
    top = await drive.files.make_folder(TOP, None, _KEY)
    folder = await drive.files.make_folder(title.strip()[:_NAME_LENGTH] or "Project", top, str(project_id))
    await forget_folder(session, project_id)
    await keep_folder(session, project_id, account_id, folder, yours=False)
    return folder


async def keep_folder(session: AsyncSession, project_id: UUID, account_id: str, folder: str, *, yours: bool) -> None:
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "project_id": project_id}
    await session.execute(insert(DriveFolder).values(**values, account_id=account_id, folder_id=folder, yours=yours))


async def forget_folder(session: AsyncSession, project_id: UUID) -> None:
    await session.execute(delete(DriveFolder).where(DriveFolder.project_id == project_id))
