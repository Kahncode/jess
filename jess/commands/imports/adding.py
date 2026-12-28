"""
Adding a dump to a chat (tech §4.8): you say which files it has, then send each in pieces of any size.

How much of a file is there is what the disk holds, so an upload that was cut goes on from there, whatever was lost.
"""

import asyncio
import uuid
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.imports.folder import Dumps
from jess.commands.imports.reading import queue_reading
from jess.commands.imports.views import DumpDeletedError, ImportState, get_import
from jess.commands.layer import CommandError, NotFoundError
from jess.db.chat_models import Chat
from jess.db.database import in_thread_to_its_end
from jess.db.import_models import ImportFile, ImportRow
from jess.db.user import require_user
from jess.parsing.keys import find_secrets, without_keys
from jess.parsing.model import ParseError
from jess.parsing.unpacking import DumpLimits, safe_path

_LIMITS = DumpLimits()


def _path_of(name: str) -> str:
    """Of a folder's files, the path in it."""
    try:
        path = safe_path(name)
    except ParseError as error:
        raise ValueError(str(error)) from None
    if not path:
        msg = "A file needs a name"
        raise ValueError(msg)
    return _clean(path)


def _clean(text: str) -> str:
    return without_keys(text, find_secrets(text))


class NewDumpFile(BaseModel):
    name: Annotated[str, StringConstraints(max_length=900), AfterValidator(_path_of)]
    size_bytes: Annotated[int, Field(ge=0)]


class NewImport(BaseModel):
    chat_id: UUID
    # Where it comes from, as you call it: "Notion". The next dump you name so is compared with this one
    source: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), AfterValidator(_clean)
    ]
    files: Annotated[list[NewDumpFile], Field(min_length=1, max_length=_LIMITS.files)]


class Received(BaseModel):
    """How much of the file is there now, and whether that was the last of the dump."""

    received: int
    state: ImportState


class DumpTooLargeError(CommandError):
    status = 413
    code = "too_large"

    def __init__(self) -> None:
        super().__init__(f"That is over the {_LIMITS.unpacked_bytes // 1024**3} GB I can import at once")


class NotUploadingError(CommandError):
    code = "not_uploading"

    def __init__(self) -> None:
        super().__init__("I have all of it already")


class WrongOffsetError(CommandError):
    """A piece that doesn't start where the file stops, or goes past its size: go on from `received`."""

    code = "wrong_offset"

    def __init__(self, received: int) -> None:
        super().__init__("That isn't what comes next in this file")
        self.received = received

    def details(self) -> dict[str, Any]:
        return {"received": self.received}


async def start_import(session: AsyncSession, new: NewImport) -> UUID:
    total = sum(each.size_bytes for each in new.files)
    if total > _LIMITS.unpacked_bytes:
        raise DumpTooLargeError
    Dumps.configured()
    chat = select(Chat.id).where(Chat.id == new.chat_id).with_for_update(key_share=True)
    if (await session.execute(chat)).first() is None:
        msg = "No such chat"
        raise NotFoundError(msg)
    import_id, user_id = uuid.uuid7(), await require_user(session)
    row = insert(ImportRow).values(id=import_id, user_id=user_id, chat_id=new.chat_id, source=new.source)
    await session.execute(row)
    files = [
        {"import_id": import_id, "user_id": user_id, "number": number, **each.model_dump()}
        for number, each in enumerate(new.files, start=1)
    ]
    await session.execute(insert(ImportFile), files)
    return import_id


async def receive(session: AsyncSession, import_id: UUID, number: int, offset: int, content: bytes) -> Received:
    """The next piece of a file. With the last one of the last file, Jess starts to read."""
    row = await get_import(session, import_id, lock=True)
    if row.deleted_at is not None or row.delete_asked:
        raise DumpDeletedError
    if row.state != ImportState.UPLOADING:
        raise NotUploadingError
    this = (ImportFile.import_id == import_id, ImportFile.number == number)
    size = (await session.execute(select(ImportFile.size_bytes).where(*this))).scalar_one_or_none()
    if size is None:
        msg = "No such file in this import"
        raise NotFoundError(msg)
    dump = Dumps.configured().of(import_id)
    received = await asyncio.to_thread(dump.received, number)
    if offset != received or offset + len(content) > size:
        raise WrongOffsetError(received)
    await in_thread_to_its_end(lambda: dump.append(number, content))
    received += len(content)
    if received < size or not await _is_all_there(session, import_id):
        return Received(received=received, state=ImportState.UPLOADING)
    await session.execute(update(ImportRow).where(ImportRow.id == import_id).values(state=ImportState.READING))
    await queue_reading(session, import_id)
    return Received(received=received, state=ImportState.READING)


async def _is_all_there(session: AsyncSession, import_id: UUID) -> bool:
    files = await session.execute(
        select(ImportFile.number, ImportFile.size_bytes).where(ImportFile.import_id == import_id)
    )
    dump, sizes = Dumps.configured().of(import_id), [(number, size) for number, size in files]
    return await asyncio.to_thread(lambda: all(dump.received(number) == size for number, size in sizes))
