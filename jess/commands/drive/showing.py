"""What Settings shows of an account's Drive: the folders you picked, by the names they have now, and the setup's test."""

import asyncio
from uuid import UUID

from pydantic import BaseModel

from jess.commands.connections.reading import ProblemView, signed_in
from jess.commands.connections.views import drive_choice, read_row
from jess.commands.drive.opening import open_files
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.providers.files import FilesProvider
from jess.providers.problems import PermissionMissingError, ProviderError
from shared.drive_contract import DriveSees
from shared.sign_in_contract import drive_permissions, lacking

# Folders looked at together: there may be fifty
_AT_ONCE = 5


class PickedFolder(BaseModel):
    id: str
    # Read each time, never kept. None: it can't be read, as before the sign-in for it, or it is no folder of yours
    name: str | None = None
    # How many files are in it, however deep, and whether there are more than were counted. None: it couldn't be told
    files: int | None = None
    more: bool = False


class DriveTest(BaseModel):
    # What is wrong with Drive alone, None once one request worked with all you chose allowed
    problem: ProblemView | None
    folders: list[PickedFolder]


async def try_drive(database: Database, user_id: UUID, client: SecretsClient, connection_id: UUID) -> DriveTest:
    """
    Whether each permission of your choice was allowed, Drive answers, and each folder you picked is there.

    Its transaction ends before Google is asked: opening locks the account's row, and choosing less must not wait for that.
    """
    async with database.transaction(user_id=user_id) as session:
        choice = drive_choice(await read_row(session, connection_id))
        folders = [PickedFolder(id=each) for each in (choice.folders if choice.sees is DriveSees.FOLDERS else ())]
        try:
            account = await signed_in(session, client, await read_row(session, connection_id))
            if missing := lacking(drive_permissions(choice), account.granted):
                raise PermissionMissingError(missing[-1])
            files = await open_files(session, client, connection_id)
        except ProviderError as error:
            return DriveTest(problem=ProblemView.of(error), folders=folders)
    try:
        await files.try_reading()
        turns = asyncio.Semaphore(_AT_ONCE)
        await asyncio.gather(*(_look(files, each, turns) for each in folders))
    except ProviderError as error:
        return DriveTest(problem=ProblemView.of(error), folders=folders)
    return DriveTest(problem=None, folders=folders)


async def _look(files: FilesProvider, folder: PickedFolder, turns: asyncio.Semaphore) -> None:
    async with turns:
        found = await files.find(folder.id)
        if found is None or not found.is_folder:
            return
        folder.name = found.name
        try:
            count = await files.count(folder.id)
        except ProviderError:
            # Its name is worth showing without the number
            return
        if count is not None:
            folder.files, folder.more = count.files, count.more
