"""Finding files in every Drive you connected, by their words or by the event they are attached to (tech §5.1)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from jess.commands.connections.views import read_row, vault_name
from jess.commands.drive.opening import accounts_with_files, open_files
from jess.commands.drive.views import DriveFile, FileRef
from jess.commands.layer import CommandError
from jess.commands.own_events.finding import EventNotFoundError
from jess.commands.runs.leases import HeldRun
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.providers.files import FilesProvider, OfEvent, StoredFile
from jess.providers.problems import PermissionMissingError, ProviderError
from shared.calendar_contract import MAIN
from shared.core.logging import get_logger


class DriveUnavailableError(CommandError):
    code = "drive_unavailable"

    def __init__(self, error: ProviderError) -> None:
        missing = isinstance(error, PermissionMissingError)
        super().__init__("Drive isn't allowed for this account yet" if missing else "Drive isn't answering now")


class NotInDriveError(CommandError):
    """The same whether the file is outside what you chose or nowhere: it is never said which."""

    code = "not_in_drive"

    def __init__(self) -> None:
        super().__init__("This file isn't there, or isn't among what the user lets me see in Drive")


@dataclass(frozen=True)
class FoundFiles:
    files: list[DriveFile]
    # Drives that didn't answer
    unanswered: int = 0


async def open_drive(held: HeldRun, connection_id: UUID) -> FilesProvider:
    try:
        async with held.record.transaction() as session:
            return await open_files(session, held.client, connection_id)
    except ProviderError as error:
        raise DriveUnavailableError(error) from error


async def event_named(held: HeldRun, event_id: UUID) -> tuple[UUID, OfEvent]:
    """The account an event of Jess's copy is in, and how its provider names it."""
    query = (
        select(CalendarRow.connection_id, CalendarRow.main, CalendarRow.external_id, CalendarEventRow.external_id)
        .join(CalendarRow, CalendarRow.id == CalendarEventRow.calendar_id)
        .where(CalendarEventRow.id == event_id)
    )
    async with held.record.transaction() as session:
        row = (await session.execute(query)).one_or_none()
    if row is None:
        raise EventNotFoundError
    connection_id, main, calendar, event = row
    return connection_id, OfEvent(MAIN if main else calendar, event)


async def search_drive(held: HeldRun, words: str, limit: int) -> FoundFiles:
    """The Drives' own search, a few of each in turn."""
    async with held.record.transaction() as session:
        accounts = await accounts_with_files(session)
    found: list[list[DriveFile]] = []
    unanswered = 0
    for connection_id in accounts:
        try:
            files = await (await open_drive(held, connection_id)).search(words)
        except (DriveUnavailableError, ProviderError) as error:
            # The other accounts are still worth an answer
            get_logger().warning("A Drive could not be searched", error=type(error).__name__)
            unanswered += 1
        else:
            found.append([DriveFile.of(connection_id, each) for each in files])
    longest = max(map(len, found), default=0)
    turns = [each[turn] for turn in range(longest) for each in found if turn < len(each)]
    return FoundFiles(turns[:limit], unanswered)


async def attached_files(held: HeldRun, event_id: UUID, limit: int) -> FoundFiles:
    """Those attached to an event that Jess may read, such as the notes of the meeting."""
    connection_id, event = await event_named(held, event_id)

    async def look(files: FilesProvider) -> list[StoredFile]:
        ids = (await files.attached_to(event))[:limit]
        seen = [await files.find(each, event) for each in ids]
        return [each for each in seen if each is not None]

    files = await open_drive(held, connection_id)
    return FoundFiles([DriveFile.of(connection_id, each) for each in await answered(look, files)])


async def find_file(held: HeldRun, ref: FileRef, event: OfEvent | None = None) -> tuple[FilesProvider, StoredFile]:
    """The file itself, behind a shortcut too, which is looked for like any other. Raises `NotInDriveError`."""

    async def look(files: FilesProvider) -> StoredFile | None:
        found = await files.find(ref.file_id, event)
        if found is not None and found.leads_to is not None:
            return await files.find(found.leads_to)
        return found

    files = await open_drive(held, ref.connection_id)
    if (file := await answered(look, files)) is None:
        raise NotInDriveError
    return files, file


async def answered[T](ask: Callable[[FilesProvider], Awaitable[T]], files: FilesProvider) -> T:
    try:
        return await ask(files)
    except ProviderError as error:
        raise DriveUnavailableError(error) from error


async def space_of(held: HeldRun, connection_id: UUID) -> tuple[str, UUID, str]:
    """An account as an effect names it: its secrets' connection, its space and its name."""
    async with held.record.transaction() as session:
        row = await read_row(session, connection_id)
        return vault_name(row), row.space_id, row.name
