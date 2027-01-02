"""
The tools on the files of a run's project (features §15, tech §4.9): listed, read, taken among the task's, and saved.

A run reaches those of its own project, or of its space's when it is about none (`jess.commands.project_files.of_runs`).
Each answer names the project as an item, so what was read is recorded as read from it. Only reading or taking a file
gives its version, which a save must name: Jess never saves over one it hasn't read.
"""

import asyncio
import io
from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from jess.commands.effects.requesting import RequestEffect
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.project_files.at_work import file_at_work, look_again
from jess.commands.project_files.commands import SaveProjectFile, staged
from jess.commands.project_files.of_runs import check_project, projects_of_run
from jess.commands.project_files.paths import MAX_PATH
from jess.commands.project_files.places import AsksFirstError, OldVersionError, PlaceFailedError
from jess.commands.project_files.reading import MadeBy, ProjectFileView, open_project_file
from jess.commands.project_files.rows import project, rows_of
from jess.commands.workspaces.room import MEGABYTE
from jess.data_files import OpenFile
from jess.outside.sources import Whose, declare
from jess.settings import get_settings
from jess.tools.asking import NoArguments
from jess.tools.code import Path
from jess.tools.effects import EffectResult
from jess.tools.files import NotTextError, content_of, put_file
from jess.tools.project_files_shared import (
    NotReadError,
    TakesAYesError,
    WithFile,
    asking_for_permission,
    beside,
    made_by_run,
    save_asking,
)
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from jess.tools.sandboxed import ASKS_FOR_ROOM, opened

_READ_AT_ONCE = 20_000
_MOST_LISTED = 500


class TooLargeError(CommandError):
    code = "too_large"

    def __init__(self) -> None:
        super().__init__("This file is larger than all the files of a task may be: the user has to open it")


class ProjectFileHere(BaseModel):
    file_id: UUID
    path: str
    size_bytes: int
    made_by: MadeBy
    changed_at: datetime
    untrusted: bool


class FilesOfProject(BaseModel):
    # The project
    item_id: UUID
    files: list[ProjectFileHere]
    # How many more there are
    more: int
    # Why its place couldn't be looked at, so these are as last seen. Null: it was
    unread: str | None


class ProjectFilesHere(BaseModel):
    projects: list[FilesOfProject]


class ReadWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: UUID
    # The first character to read
    start: Annotated[int, Field(ge=0)] = 0


class ProjectFileText(WithFile):
    item_id: UUID
    # What a save of this file starts from
    version: str
    text: str
    # Where to go on reading; null: that was the end
    next_start: int | None
    untrusted: bool


class TakeWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: UUID
    # What it is called among the task's files
    task_path: Path


class Taken(WithFile):
    item_id: UUID
    version: str
    size_bytes: int
    untrusted: bool


class SaveWanted(BaseModel):
    """Its content is `text`, or the task's file `task_path`: one of the two."""

    model_config = ConfigDict(extra="forbid")
    # The project, by its id
    project_id: UUID
    path: Annotated[str, StringConstraints(min_length=1, max_length=MAX_PATH)]
    # The version you read, for a file that is there. Null: a new file
    from_version: str | None = None
    text: Annotated[str, StringConstraints(max_length=200_000)] | None = None
    task_path: Path | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.text is None) == (self.task_path is None):
            error = "Give text or task_path"
            raise ValueError(error)
        return self


class SavedFile(BaseModel):
    item_id: UUID
    file_id: UUID
    version: str
    size_bytes: int


declare(ProjectFileHere, Whose.ROW, "made_by")
declare(FilesOfProject, Whose.PART, "unread")
declare(ProjectFilesHere, Whose.YOURS)
declare(ProjectFileText, Whose.ROW, "version")
declare(Taken, Whose.ROW, "version")
declare(SavedFile, Whose.YOURS)


@tool(
    "project_files_list",
    "List the files kept with the project of this chat or task: plans, research and comparisons you maintain, and those"
    " the user added. They stay, unlike the files of a task.",
    NoArguments,
    answers=ProjectFilesHere,
)
async def list_files(call: Call, _: NoArguments) -> Result:
    found: list[FilesOfProject] = []
    async with call.transaction() as session:
        projects = await projects_of_run(session, call.held)
    for project_id in projects:
        unread = None
        try:
            async with asking_for_permission(call), call.held.record.transaction() as session:
                await look_again(session, project_id)
        except PlaceFailedError as error:
            unread = str(error)
        async with call.transaction() as session:
            rows = await rows_of(session, project_id)
            views = [ProjectFileView.of(each).model_dump() for each in rows[:_MOST_LISTED]]
            files = [ProjectFileHere.model_validate({**each, "file_id": each["id"]}) for each in views]
            more = max(len(rows) - _MOST_LISTED, 0)
            found.append(FilesOfProject(item_id=project_id, files=files, more=more, unread=unread))
    return Result(f"Listed {sum(len(each.files) for each in found)} files", ProjectFilesHere(projects=found))


@tool(
    "project_files_read",
    "Read a text file of the project, from a position or from the start. For any other, take it among the task's files"
    " with project_files_take.",
    ReadWanted,
    answers=ProjectFileText,
)
async def read_file(call: Call, wanted: ReadWanted) -> Result:
    async with asking_for_permission(call), call.held.record.transaction() as session:
        work = await file_at_work(session, call.held, wanted.file_id)
        row, held = work.row, await open_project_file(session, work.row)
    text = await asyncio.to_thread(_part, held, wanted.start)
    following = wanted.start + _READ_AT_ONCE if len(text) > _READ_AT_ONCE else None
    shown = ProjectFileText(
        item_id=row.project_id,
        version=row.version,
        text=text[:_READ_AT_ONCE],
        next_start=following,
        untrusted=row.untrusted,
        **dict(beside(work)),
    )
    return Result("Read a file of the project", shown)


def _part(held: OpenFile, start: int) -> str:
    """One character more than is read at once says that there is more. Never the whole file in memory."""
    with io.TextIOWrapper(held.file, encoding="utf-8", newline="") as file:
        try:
            while start > 0 and (passed := file.read(min(start, MEGABYTE))):
                start -= len(passed)
            text = file.read(_READ_AT_ONCE + 1)
        except UnicodeDecodeError:
            raise NotTextError from None
    if "\0" in text:
        raise NotTextError
    return text


@tool(
    "project_files_take",
    "Put a file of the project among the files of this task, so that code can work on it. Save what it became with"
    " project_files_save.",
    TakeWanted,
    answers=Taken,
    commands=ASKS_FOR_ROOM,
)
async def take_file(call: Call, wanted: TakeWanted) -> Result:
    async with asking_for_permission(call), call.held.record.transaction() as session:
        work = await file_at_work(session, call.held, wanted.file_id)
        row = work.row
        # A run holds the task's files in memory, never more than twice this
        if row.size_bytes > 2 * get_settings().workspaces.max_mb * MEGABYTE:
            raise TooLargeError
        held = await open_project_file(session, row)
    with held.file:
        content = await asyncio.to_thread(held.file.read)
    await put_file(call, wanted.task_path, content, outside=row.untrusted)
    about = {"item_id": row.project_id, "version": row.version, "untrusted": row.untrusted}
    taken = Taken(**about, size_bytes=len(content), **dict(beside(work)))
    return Result("Put a file of the project with the task's", taken)


@tool(
    "project_files_save",
    "Save a file with the project, for good: a new one, or a new version of one you read (give its version as"
    " `from_version`). Every version is kept. When it is refused as old, read the file again and make your change on"
    " what it says now.",
    SaveWanted,
    answers=SavedFile,
    given_to=NOT_SUB_RUNS,
    commands=(SaveProjectFile,),
)
async def save_file(call: Call, wanted: SaveWanted) -> Result:
    content, outside = await _content(call, wanted)
    try:
        return await _saved(call, wanted, content, outside=outside)
    except AsksFirstError as error:
        raise TakesAYesError(error) from error


@tool(
    "project_files_save_asking",
    "The same as project_files_save, for a text file it refused as `asks_first`: one that others see in Drive, or a"
    " Google document, in Markdown. Made at once, or asked with a card.",
    SaveWanted,
    answers=(SavedFile, EffectResult),
    given_to=NOT_SUB_RUNS,
    commands=(SaveProjectFile, RequestEffect),
)
async def save_file_asking(call: Call, wanted: SaveWanted) -> Result:
    content, outside = await _content(call, wanted)
    try:
        return await _saved(call, wanted, content, outside=outside)
    except AsksFirstError as error:
        async with call.held.record.transaction() as session:
            made = await made_by_run(session, call, outside=outside)
        return await save_asking(call, error, wanted.project_id, wanted.path, wanted.from_version, content, made)


async def _content(call: Call, wanted: SaveWanted) -> tuple[bytes, bool]:
    """And whether someone else's words are in it."""
    if wanted.task_path is None:
        return (wanted.text or "").encode(), False
    before = await opened(call, to_read=True)
    return content_of(before, wanted.task_path), before.tainted


async def _saved(call: Call, wanted: SaveWanted, content: bytes, *, outside: bool) -> Result:
    async with asking_for_permission(call), call.transaction() as session:
        await check_project(session, call.held, wanted.project_id)
        of_project = await project(session, wanted.project_id)
        made = await made_by_run(session, call, outside=outside)
        path = await staged(session, content)
        try:
            new = SaveProjectFile(
                project_id=of_project.id, path=wanted.path, from_version=wanted.from_version, content=path, made=made
            )
            done = await execute(session, new, actor=Actor.JESS)
        except OldVersionError as error:
            raise NotReadError from error
        finally:
            await asyncio.to_thread(path.unlink, missing_ok=True)
    file = done.value
    saved = SavedFile(item_id=file.project_id, file_id=file.id, version=file.version, size_bytes=file.size_bytes)
    return Result(done.summary or "Nothing changed", saved)
