"""
The tools on files in Drive (features §18b, tech §5.1): found and read where they are, never copied.

All of it is someone else's words, whoever owns the file, so either taints the run, and each file is recorded as read
(`run_sources`). `secrets` holds both to what the user chose. The changes are in `jess.tools.drive_changes`.
"""

from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from jess.commands.drive.finding import attached_files, search_drive
from jess.commands.drive.reading import read_file
from jess.commands.drive.views import DriveFile, DrivePassage, FileRef
from jess.commands.sources.views import Position
from jess.outside.sources import Whose, declare
from jess.tools.registry import Call, Result, tool

_PASSAGES_READ = 10


class FindWanted(BaseModel):
    """One of the two."""

    model_config = ConfigDict(extra="forbid")
    words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = None
    # An event, by its id in calendar_read: the files attached to it, such as the notes of the meeting
    event_id: UUID | None = None
    limit: Annotated[int, Field(ge=1, le=20)] = 10

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.words is None) == (self.event_id is None):
            error = "Give words or event_id"
            raise ValueError(error)
        return self


class FilesFound(BaseModel):
    files: list[DriveFile]
    # Drives that didn't answer, so there may be more
    drives_unanswered: int = 0


class FileWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: FileRef
    # The event it was found by, when it was found so
    event_id: UUID | None = None
    # The position of the first passage to read
    from_position: Position = 0


class FileRead(BaseModel):
    file: DriveFile
    passages: list[DrivePassage]
    # Where to go on reading; null: that was the end
    next_position: int | None


declare(FileRef, Whose.PART, "file_id")
declare(DriveFile, Whose.ROW, "kind", "link")
declare(DrivePassage, Whose.ROW)


@tool(
    "drive_find",
    "Find files in the user's Drive, by words in their name or text (`words`), or those attached to a calendar event"
    " (`event_id`), as the notes of a meeting are. Only what the user lets Jess see is found. Give the user the link of"
    " a file you rely on, and read it with drive_read.",
    FindWanted,
    answers=FilesFound,
)
async def find(call: Call, wanted: FindWanted) -> Result:
    if wanted.event_id is not None:
        found = await attached_files(call.held, wanted.event_id, wanted.limit)
    else:
        found = await search_drive(call.held, wanted.words or "", wanted.limit)
    return Result(f"Found {len(found.files)}", FilesFound(files=found.files, drives_unanswered=found.unanswered))


@tool(
    "drive_read",
    "Read a file in the user's Drive that drive_find gave, some passages at a time. For one found by an event, give"
    " that event too. Pictures and recordings can't be read this way.",
    FileWanted,
    answers=FileRead,
)
async def read(call: Call, wanted: FileWanted) -> Result:
    file, passages, following = await read_file(
        call.held, wanted.file, wanted.event_id, wanted.from_position, _PASSAGES_READ
    )
    return Result("Read a file in Drive", FileRead(file=file, passages=passages, next_position=following))
