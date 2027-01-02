"""
The tools on the files of a task (tech §1.7): listed, read and written, a file you added put among them, one kept.

They go when the task closes, or after 14 days without use: what is worth keeping is kept with the task.
"""

import asyncio
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select

from jess.commands.items.common import ItemNotFoundError
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.sources.adding import FileName, add_source
from jess.commands.sources.files import SourceFiles
from jess.commands.sources.views import SourceFile, SourceState, as_file, get_source
from jess.commands.workspaces.kept import Opened, is_tainted
from jess.db.models import Item
from jess.db.source_models import KeptFile, SourceRow
from jess.outside.sources import Whose, declare
from jess.tools.asking import NoArguments
from jess.tools.code import Path
from jess.tools.registry import CHATS, Call, GivenTo, Result, tool
from jess.tools.sandboxed import ASKS_FOR_ROOM, keep_files, opened

_READ_AT_ONCE = 20_000
_MOST_LISTED = 500
_KEEPS = CHATS | {GivenTo.ROUTINE, GivenTo.BACKGROUND}
# What isn't read yet may be waiting for your word on what it says
_READABLE = (SourceState.READY, SourceState.UNREADABLE)


class NoSuchFileError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The task has no such file: files_list has their names")


class NotTextError(CommandError):
    code = "not_text"

    def __init__(self) -> None:
        super().__init__("This file isn't text: read it with code")


class NotReadYetError(CommandError):
    code = "not_read_yet"

    def __init__(self) -> None:
        super().__init__("This file isn't read and checked yet, or is only an email: it can't be put with the others")


class NameTakenError(CommandError):
    code = "name_taken"

    def __init__(self) -> None:
        super().__init__("There is a folder of that name, a link, or a file where its folder would be")


class FileHere(BaseModel):
    path: str
    size_bytes: int


class FilesHere(BaseModel):
    files: list[FileHere]
    # How many more there are
    more: int
    # Links, which are never followed
    refused: list[str]
    # Those kept with the task, which files_add puts among its files again
    kept: list[SourceFile]
    untrusted: bool


class ReadFileWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Path
    # The first character to read
    start: Annotated[int, Field(ge=0)] = 0


class FileText(BaseModel):
    text: str
    # Where to go on reading; null: that was the end
    next_start: int | None
    untrusted: bool


class WriteFileWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Path
    text: Annotated[str, StringConstraints(max_length=200_000)]


class Written(BaseModel):
    size_bytes: int


class AddFileWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    path: Path


class Added(BaseModel):
    file: SourceFile
    size_bytes: int


class KeepFileWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Path
    # What the user will see it called
    name: FileName
    # The task to keep it with
    item_id: UUID


class Kept(BaseModel):
    file: SourceFile


declare(FileHere, Whose.PART)
declare(FilesHere, Whose.ROW)
declare(FileText, Whose.ROW)


async def _whose(call: Call, before: Opened) -> bool:
    async with call.transaction() as session:
        return before.tainted or await is_tainted(session, call.held)


def content_of(before: Opened, path: str) -> bytes:
    if (content := before.held.files.get(path)) is None:
        raise NoSuchFileError
    return content


@tool(
    "files_list",
    "List the files of this task, where code runs, and those kept with it.",
    NoArguments,
    answers=FilesHere,
)
async def list_files(call: Call, _: NoArguments) -> Result:
    before = await opened(call, to_read=True)
    files = [FileHere(path=name, size_bytes=len(each)) for name, each in before.held.files.items() if name[-1] != "/"]
    kept: list[SourceFile] = []
    if before.item_id is not None:
        async with call.transaction() as session:
            query = select(SourceRow).join(KeptFile, KeptFile.source_id == SourceRow.id)
            query = query.where(KeptFile.item_id == before.item_id).order_by(KeptFile.id)
            kept = [as_file(each) for each in (await session.execute(query)).scalars()]
    content = FilesHere(
        files=files[:_MOST_LISTED],
        more=max(len(files) - _MOST_LISTED, 0),
        refused=list(before.held.refused)[:_MOST_LISTED],
        kept=kept,
        untrusted=await _whose(call, before),
    )
    return Result(f"Listed {len(files)} files", content)


@tool(
    "files_read", "Read a text file of this task, from a position or from the start.", ReadFileWanted, answers=FileText
)
async def read_file(call: Call, wanted: ReadFileWanted) -> Result:
    before = await opened(call, to_read=True)
    try:
        text = content_of(before, wanted.path).decode("utf-8")
    except UnicodeDecodeError:
        raise NotTextError from None
    if "\0" in text:
        raise NotTextError
    end = wanted.start + _READ_AT_ONCE
    following = end if end < len(text) else None
    shown = FileText(text=text[wanted.start : end], next_start=following, untrusted=await _whose(call, before))
    return Result("Read a file", shown)


@tool(
    "files_write",
    "Write a text file of this task, in the place of the one there is.",
    WriteFileWanted,
    answers=Written,
    commands=ASKS_FOR_ROOM,
)
async def write_file(call: Call, wanted: WriteFileWanted) -> Result:
    content = wanted.text.encode()
    await put_file(call, wanted.path, content)
    return Result("Wrote a file", Written(size_bytes=len(content)))


async def put_file(call: Call, path: str, content: bytes, *, outside: bool = False) -> None:
    before = await opened(call)
    done = await keep_files(call, before, {**before.held.files, path: content}, outside=outside)
    if path in done.refused:
        raise NameTakenError


@tool(
    "files_add",
    "Put a file the user added among the files of this task, by its source_id, so that code can work on it.",
    AddFileWanted,
    answers=Added,
    commands=ASKS_FOR_ROOM,
)
async def add_file(call: Call, wanted: AddFileWanted) -> Result:
    async with call.transaction() as session:
        source = await get_source(session, wanted.source_id)
        if source.sha256 is None or source.state not in _READABLE:
            raise NotReadYetError
        file, sha256 = as_file(source), source.sha256
    content = await asyncio.to_thread(SourceFiles.configured().path(sha256).read_bytes)
    # Always someone else's words, as whoever reads it anywhere else is told
    await put_file(call, wanted.path, content, outside=True)
    return Result("Put a file the user added with the others", Added(file=file, size_bytes=len(content)))


@tool(
    "files_keep",
    "Keep a file of this task for good, with a task: the others go when it closes, or after two weeks without use. Only"
    " for a result the user will want, such as a report.",
    KeepFileWanted,
    answers=Kept,
    given_to=_KEEPS,
)
async def keep_file(call: Call, wanted: KeepFileWanted) -> Result:
    content = content_of(await opened(call, to_read=True), wanted.path)
    async with call.transaction() as session:
        if (item := await session.get(Item, wanted.item_id)) is None:
            raise ItemNotFoundError
        source = await add_source(session, wanted.name, content, item.space_id, item_id=item.id)
        file = as_file(source)
    return Result("Kept a file with the task", Kept(file=file))
