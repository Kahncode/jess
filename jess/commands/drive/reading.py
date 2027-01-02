"""
What is in a file of a Drive, as passages (tech §2.9): read there each time, by the process that can reach nothing.

Its text goes to no table and no log. A picture, a recording and a kind that needs a reader of its own aren't read:
that takes a model or a script, and what it wrote down would have to be kept.
"""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from jess.commands.drive.finding import NotInDriveError, answered, event_named, find_file
from jess.commands.drive.views import DriveFile, DrivePassage, FileRef
from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.sources.passages import passages
from jess.parsing import ParseError, parse
from jess.providers.files import FileTooLargeError, FileUnreadableError, OfEvent, StoredFile


class CantReadFileError(CommandError):
    code = "cant_read_file"


async def read_file(
    held: HeldRun, ref: FileRef, event_id: UUID | None, position: int, limit: int
) -> tuple[DriveFile, list[DrivePassage], int | None]:
    """Some of its passages from a position, and where the rest is. `event_id`: the event it is attached to."""
    event = None
    if event_id is not None:
        connection_id, event = await event_named(held, event_id)
        if connection_id != ref.connection_id:
            raise NotInDriveError
    file, parts = await parts_of(held, ref, event)
    said = [
        DrivePassage(position=number, label=each.label, text=each.text) for number, each in enumerate(passages(parts))
    ]
    last = position + limit
    return DriveFile.of(ref.connection_id, file), said[position:last], last if last < len(said) else None


async def parts_of(held: HeldRun, ref: FileRef, event: OfEvent | None) -> tuple[StoredFile, list[tuple[str, str]]]:
    """All its text, each part with where it is. `event`: one it is attached to."""
    files, file = await find_file(held, ref, event)
    try:
        content = await answered(lambda opened: opened.read(file, event), files)
    except FileTooLargeError:
        words = "This file is too large for me to read. Give the user its link"
        raise CantReadFileError(words) from None
    except FileUnreadableError:
        words = "This is a folder, or a kind of file with no text to read"
        raise CantReadFileError(words) from None
    if content is None:
        raise NotInDriveError
    return file, await _text_of(content)


async def _text_of(content: bytes) -> list[tuple[str, str]]:
    try:
        with TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            await asyncio.to_thread(path.write_bytes, content)
            parsed = await parse(path)
    except ParseError as error:
        raise CantReadFileError(str(error)) from None
    said = [(each.label, each.text) for each in parsed.parts if each.text.strip()]
    if not parsed.readable or (parsed.parts and not said and any(each.picture for each in parsed.parts)):
        words = "I can't read this kind of file in Drive. The user can add it to me instead"
        raise CantReadFileError(words)
    return said
