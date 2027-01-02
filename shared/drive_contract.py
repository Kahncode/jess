"""
Files in an account's Drive, as `jess` and the `secrets` container say it to each other (tech §5.1, D184).

What you let Jess see there (`DriveChoice`), and the one change an effect makes (`FileChange`), which `jess` declares and
`secrets` compares with the request, then writes itself. Nothing here is Google's own: that is in `jess_secrets.google`.
"""

import hashlib
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from shared.secrets_contract import Connection, Data

MOST_FOLDERS = 50
# Of a file Jess writes
MOST_TEXT = 1_000_000

FileId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,200}$")]


class DriveSees(StrEnum):
    """What Jess sees, each with all of the one before. Stored: never rename one."""

    # Nothing but the files it makes
    MADE = "made"
    # And the notes of meetings, by the events of your calendars they are attached to
    MEET = "meet"
    # And what is in the folders you picked
    FOLDERS = "folders"
    ALL = "all"


class DriveChoice(Data):
    """`write`: it may also create, move and change files there. Those it makes, it always may."""

    sees: DriveSees = DriveSees.MADE
    write: bool = False
    # The provider's ids. Kept while another choice is made: only `folders` uses them
    folders: Annotated[tuple[FileId, ...], Field(max_length=MOST_FOLDERS)] = ()

    @model_validator(mode="after")
    def _writes_where_it_sees(self) -> Self:
        if self.write and self.sees not in {DriveSees.FOLDERS, DriveSees.ALL}:
            msg = "Filing things needs folders, or all of Drive"
            raise ValueError(msg)
        return self


class KeepDrive(Data):
    """Your choice for an account, in the place of the one before."""

    user: UUID
    connection: Connection
    choice: DriveChoice
    # The folders of yours that projects keep their files in: Jess may save there without asking, as in those it made
    projects: tuple[FileId, ...] = ()


class DriveAction(StrEnum):
    """What an effect does to a file. Stored: never rename one."""

    CREATE = "drive.create"
    CHANGE = "drive.change"
    MOVE = "drive.move"
    SHARE = "drive.share"
    # To the trash, where it stays 30 days
    DELETE = "drive.delete"
    # An answer to a comment on it, in the same thread
    ANSWER = "drive.answer"


# You see these first each time, whatever your rules say
ALWAYS_ASKED = frozenset({DriveAction.SHARE, DriveAction.DELETE})


class FileKind(StrEnum):
    # The provider's own, made from Markdown
    DOCUMENT = "document"
    TEXT = "text"


class ShareRole(StrEnum):
    READER = "reader"
    COMMENTER = "commenter"
    WRITER = "writer"


_FIELDS: dict[DriveAction, tuple[frozenset[str], frozenset[str]]] = {
    # What each needs, and what it may have beside
    DriveAction.CREATE: (frozenset({"name", "kind", "text"}), frozenset({"folder"})),
    DriveAction.CHANGE: (frozenset({"file", "text"}), frozenset()),
    DriveAction.MOVE: (frozenset({"file", "folder"}), frozenset()),
    DriveAction.SHARE: (frozenset({"file", "to", "role"}), frozenset()),
    DriveAction.DELETE: (frozenset({"file"}), frozenset()),
    DriveAction.ANSWER: (frozenset({"file", "comment", "text"}), frozenset()),
}


class FileChange(Data):
    """One change to one file, never to a folder. What is None isn't part of it."""

    action: DriveAction
    file: FileId | None = None
    name: Annotated[str, StringConstraints(min_length=1, max_length=200)] | None = None
    # Where it goes. None for a new file: the top of your Drive
    folder: FileId | None = None
    kind: FileKind | None = None
    # The hash of what is written in it
    text: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    to: Annotated[str, StringConstraints(pattern=r"^[^\s@<>,;]+@[^\s@<>,;]+$", max_length=320)] | None = None
    role: ShareRole | None = None
    # The comment that is answered
    comment: FileId | None = None

    @model_validator(mode="after")
    def _whole(self) -> Self:
        needs, may = _FIELDS[self.action]
        given = {name for name, value in self if value is not None} - {"action"}
        if not needs <= given <= needs | may:
            msg = f"{self.action} needs {', '.join(sorted(needs))}"
            raise ValueError(msg)
        return self

    @property
    def target(self) -> str:
        """The file, or the comment; of a new one, its name and place, which stay when its text is worded again."""
        if self.comment is not None:
            return f"comment:{self.file}:{self.comment}"
        if self.file is not None:
            return f"file:{self.file}"
        return f"new_file:{hashlib.sha256(f'{self.folder}/{self.name}'.encode()).hexdigest()}"


class FolderCount(Data):
    """How many files are in a folder and those below it. `more`: there are others, not counted."""

    files: int
    more: bool


class ChangeRequest(Data):
    """The body of the one write `jess` asks for: `secrets` writes the provider's own from it."""

    change: FileChange
    text: Annotated[str | None, Field(max_length=MOST_TEXT, repr=False)] = None


def digest_of_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
