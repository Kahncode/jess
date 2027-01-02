"""
The tools that change files in Drive (features §18b, D184): each is an effect, made at once or asked with a card.

The model names a file and a folder as `drive_find` gave them. Their names, and who sees them, are read by code.
"""

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.drive.filing import ChangeFile, CreateFile, DeleteFile, MoveFile, ShareFile
from jess.commands.drive.finding import find_file, space_of
from jess.commands.drive.opening import accounts_with_files
from jess.commands.drive.views import FileRef
from jess.commands.effects.requesting import RequestEffect
from jess.commands.layer import CommandError
from jess.providers.files import StoredFile
from jess.tools.effects import EffectResult, run_effect
from jess.tools.own_events import EmailAddress, Name
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from shared.drive_contract import MOST_TEXT, FileKind, ShareRole

WRITES = (RequestEffect,)
type Written = Annotated[str, StringConstraints(max_length=MOST_TEXT)]


class NewFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    text: Written
    # `document`: a Google document, written in Markdown. `text`: a plain text file
    kind: FileKind = FileKind.DOCUMENT
    # A folder drive_find gave. Null: the top of the Drive
    folder: FileRef | None = None
    # Whose Drive, when there are several and no folder says so
    connection_id: UUID | None = None


class FileNamed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: FileRef


class FileWritten(FileNamed):
    # All of the new text: it takes the place of what is there. Of a Google document, in Markdown
    text: Written


class FileMoved(FileNamed):
    to: Annotated[FileRef, Field(description="A folder drive_find gave, in the same Drive")]


class FileShared(FileNamed):
    address: EmailAddress
    # Whose address it is, as the user calls them
    name: Name | None = None
    role: ShareRole = ShareRole.READER


class SayWhichDriveError(CommandError):
    code = "say_which_drive"

    def __init__(self, *, none: bool) -> None:
        super().__init__("No Drive is connected" if none else "There are several Drives: say which, by connection_id")


class NotAFolderError(CommandError):
    code = "not_a_folder"

    def __init__(self) -> None:
        super().__init__("This isn't a folder of the same Drive")


class IsFolderError(CommandError):
    code = "is_a_folder"

    def __init__(self) -> None:
        super().__init__("This is a folder: files are changed one at a time")


async def in_account(call: Call, connection_id: UUID) -> dict[str, Any]:
    connection, space_id, account = await space_of(call.held, connection_id)
    return {
        "connection": connection,
        "connection_id": connection_id,
        "space_id": space_id,
        "account": account[:200],
    }


async def in_folder(call: Call, ref: FileRef) -> dict[str, Any]:
    _, found = await find_file(call.held, ref)
    if not found.is_folder:
        raise NotAFolderError
    return {"folder": found.external_id, "folder_name": found.name, "folder_shared": found.shared}


async def of_file(call: Call, ref: FileRef) -> dict[str, Any]:
    _, found = await find_file(call.held, ref)
    if found.is_folder:
        raise IsFolderError
    return await in_account(call, ref.connection_id) | _named(found)


def _named(file: StoredFile) -> dict[str, Any]:
    return {"file_id": file.external_id, "name": file.name}


async def _only_drive(call: Call) -> UUID:
    async with call.held.record.transaction() as session:
        accounts = await accounts_with_files(session)
    if len(accounts) != 1:
        raise SayWhichDriveError(none=not accounts)
    return accounts[0]


@tool(
    "drive_create",
    "Create a file in the user's Drive: a Google document or a text file. Done at once, or asked with a card, as when"
    " others see the folder. For something the user wants there; notes on a task go in the task.",
    NewFile,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def create(call: Call, new: NewFile) -> Result:
    where = new.connection_id if new.folder is None else new.folder.connection_id
    where = where or await _only_drive(call)
    folder = {} if new.folder is None else await in_folder(call, new.folder)
    given = await in_account(call, where) | folder
    return await run_effect(call, CreateFile(**given, name=new.name, text=new.text, kind=new.kind))


@tool(
    "drive_change",
    "Write a file in the user's Drive again, a Google document or a text file: the new text takes the place of all"
    " that is there, so read it whole first. Drive keeps the version before. Done at once, or asked with a card.",
    FileWritten,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def change(call: Call, to: FileWritten) -> Result:
    return await run_effect(call, ChangeFile(**await of_file(call, to.file), text=to.text))


@tool(
    "drive_move",
    "Move a file of the user's Drive to another folder. Done at once, or asked with a card, as when others see it.",
    FileMoved,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def move(call: Call, to: FileMoved) -> Result:
    if to.to.connection_id != to.file.connection_id:
        raise NotAFolderError
    return await run_effect(call, MoveFile(**await of_file(call, to.file), **await in_folder(call, to.to)))


@tool(
    "drive_share",
    "Share a file of the user's Drive with someone, by their email address. Always asked with a card: Google emails"
    " them. Name only someone the user wants to have it.",
    FileShared,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def share(call: Call, to: FileShared) -> Result:
    given = await of_file(call, to.file)
    return await run_effect(call, ShareFile(**given, to=to.address, to_name=to.name, role=to.role))


@tool(
    "drive_delete",
    "Put a file of the user's Drive in its trash, where it stays 30 days. Always asked with a card.",
    FileNamed,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def delete(call: Call, named: FileNamed) -> Result:
    return await run_effect(call, DeleteFile(**await of_file(call, named.file)))
