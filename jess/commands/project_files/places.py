"""
A place where a project's files are (tech §4.9): one interface, so that another can be added (D221).

Each change names the version it started from, and is refused when the file has another by now: nothing is ever saved
over a version nobody read. A change is taken back should the session's transaction fail. Register a place with
`register_place`; the tests of the interface (`tests/test_file_places.py`) then run on it.
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from typing import Annotated, Any, ClassVar
from uuid import UUID

from pydantic import AfterValidator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError, NotFoundError
from jess.data_files import OpenFile
from jess.providers.project_files import FileComment
from shared.sign_in_contract import Permission

JESS, DRIVE = "jess", "drive"


class NoSuchProjectFileError(NotFoundError):
    def __init__(self, what: str = "No such file in this project") -> None:
        super().__init__(what)


class OldVersionError(CommandError):
    """The file changed since the version the change started from: nothing was saved."""

    code = "old_version"

    def __init__(self, current: str | None) -> None:
        super().__init__("This file has a newer version than the one you started from: read it first")
        self.current = current

    def details(self) -> dict[str, Any]:
        return {"current": self.current}


class PathTakenError(CommandError):
    code = "path_taken"

    def __init__(self) -> None:
        super().__init__("There is a file or a folder of that name in this project")


class BadPathError(CommandError):
    status = HTTPStatus.UNPROCESSABLE_CONTENT
    code = "bad_path"

    def __init__(self, why: str) -> None:
        super().__init__(f"A file can't be called that: {why}")


class DiskFullError(CommandError):
    status = HTTPStatus.INSUFFICIENT_STORAGE
    code = "disk_full"

    def __init__(self) -> None:
        super().__init__("There is no room left on the server's disk: nothing was saved, and the last version is whole")


class PlaceFailedError(CommandError):
    """The place couldn't do it: nothing changed."""

    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "files_unavailable"

    def __init__(self, why: str) -> None:
        super().__init__(f"The project's files can't be read or written: {why}")


class CantKeepError(CommandError):
    """The place can't have this file, whatever is done: a move leaves it where it is, and says why."""

    code = "cant_keep"


class AsksFirstError(CantKeepError):
    """
    Saving it there takes your yes.

    `file_id`, or for a new one `folder_id`, and its account: what the effect is about. Neither: no effect makes it, so
    you do in Drive.
    """

    code = "asks_first"

    def __init__(
        self, why: str, connection_id: UUID, *, file_id: str | None = None, folder_id: str | None = None
    ) -> None:
        super().__init__(why)
        self.connection_id = connection_id
        self.file_id = file_id
        self.folder_id = folder_id


class NotAllowedInDriveError(PlaceFailedError):
    """A permission is missing. It says which, and where to give it."""

    code = "drive_not_allowed"

    def __init__(self, permission: Permission, connection_id: UUID, account: str) -> None:
        self.permission = permission
        self.connection_id = connection_id
        self.account = account
        self.needs = _NEEDS[permission]
        super().__init__(f"I need your permission to {self.needs}: allow it for {account}, in Settings, Connections")

    def details(self) -> dict[str, Any]:
        return {"permission": self.permission.value, "connection_id": str(self.connection_id)}


_NEEDS = {
    Permission.DRIVE_READ: "see the folders you pick in your Drive",
    Permission.DRIVE_FILES: "keep files of my own in your Drive",
    Permission.DRIVE_WRITE: "write in the folders you pick in your Drive",
}


@dataclass(frozen=True)
class Made:
    """Who makes a version: `you` or `jess`, and whether someone else's words may be in it."""

    by: str
    untrusted: bool


@dataclass(frozen=True)
class Version:
    id: str
    at: datetime
    made: Made
    # What was done
    summary: str


@dataclass(frozen=True)
class Kept:
    """A file as its place has it. `path`: its path in the project, or its id there."""

    path: str
    version: str
    size: int
    # Of a version Jess knows the maker of. None: the caller knows, or it was made outside Jess
    made: Made | None = None


@dataclass(frozen=True)
class Outside:
    """A file in an account of yours."""

    connection_id: UUID
    file_id: str
    comments: tuple[FileComment, ...]


class Place(ABC):
    """The files of any project, in one place, for one transaction."""

    name: ClassVar[str]
    # What is removed there stays in its history for good
    keeps_removed: ClassVar[bool] = True

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @abstractmethod
    async def files(self, project_id: UUID, known: Mapping[str, str] | None = None) -> list[Kept]:
        """
        Every file of the project that is there.

        `known`: the version the caller has of each. It stays that one while it says what the file holds.
        """

    @abstractmethod
    async def read(self, project_id: UUID, path: str, version: str | None = None) -> OpenFile:
        """
        What this version of the file holds, whatever was done to it since. The caller closes it.

        None: as it is there now, which may be a version that Jess hasn't recorded, so whose words it holds isn't known.
        """

    @abstractmethod
    async def save(self, project_id: UUID, path: str, content: Path, was: str | None, made: Made) -> Kept:
        """
        A new version, from a file that the place may take or leave. `was`: the version it started from; None: a new file.

        The same content as before makes no version.
        """

    @abstractmethod
    async def versions(self, project_id: UUID, path: str) -> list[Version]:
        """The newest first, those from before it was renamed too."""

    @abstractmethod
    async def bring_back(self, project_id: UUID, path: str, version: str, was: str, made: Made) -> Kept:
        """An earlier version, as a new one."""

    @abstractmethod
    async def rename(self, project_id: UUID, path: str, to: str, was: str, made: Made) -> Kept: ...

    @abstractmethod
    async def remove(self, project_id: UUID, path: str, was: str, made: Made) -> None:
        """Its versions stay where the place keeps them."""

    @abstractmethod
    async def put_back(self, project_id: UUID, gone: str | None, kept: Kept | None, made: Made, summary: str) -> None:
        """For an undo: `gone` isn't there any more, and `kept` is there again, as `made` had made its version."""

    async def check_leaves(self, project_id: UUID, path: str) -> None:  # noqa: B027 - most can
        """Raises `CantKeepError` for what can't be taken anywhere else."""

    async def outside(self, project_id: UUID, path: str) -> Outside | None:  # noqa: ARG002
        """How its provider names it, and what people wrote beside it. None: it is in no account."""
        return None


PLACES: dict[str, type[Place]] = {}


def register_place(place: type[Place]) -> type[Place]:
    PLACES[place.name] = place
    return place


def _registered(name: str) -> str:
    if name not in PLACES:
        msg = f"No place of this name: {', '.join(PLACES)}"
        raise ValueError(msg)
    return name


PlaceName = Annotated[str, AfterValidator(_registered)]


def place_of(session: AsyncSession, name: str) -> Place:
    return PLACES[name](session)
