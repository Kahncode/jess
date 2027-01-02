"""The files of a project kept at a provider (tech §4.9): in one folder, each with its versions and its comments."""

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from jess.providers.writing import WriteError

GOOGLE_DOCUMENT = "application/vnd.google-apps.document"


class SeenByOthersError(WriteError):
    """Others see the file, or the folder it goes in: writing there takes your yes."""


class VersionsFullError(WriteError):
    """The provider keeps no more versions of this file for good."""


class FolderTooLargeError(Exception):
    """It holds more files than are read at once."""


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True)


class FileInFolder(_Data):
    """Its name, and those of the folders it is in, may be anyone's words."""

    external_id: str
    name: str
    # The folders it is under, from the project's
    within: tuple[str, ...] = ()
    # The one it is in
    folder: str | None = None
    kind: str
    # Its page
    link: str
    # Of what is in it
    version: str
    # The provider's own, read as text: it has no earlier version to come back to
    own_document: bool = False
    modified_at: datetime
    md5: str | None = None
    size: int = 0
    is_folder: bool = False
    # Writing in it, or taking it away, takes your yes
    others_see: bool = False


class FileVersion(_Data):
    id: str
    at: datetime
    md5: str | None = None
    size: int = 0


class CommentAnswer(_Data):
    by: str
    # The account's own, which Jess writes with too
    yours: bool
    at: datetime
    text: str


class FileComment(_Data):
    """A thread on a file. Its words are whoever's may comment there."""

    external_id: str
    # Another one at each answer
    version: str
    by: str
    yours: bool
    at: datetime
    text: str
    # What it is about, as the file said it then
    about: str | None
    answers: tuple[CommentAnswer, ...] = ()
    resolved: bool = False


class ProjectFilesProvider(Protocol):
    """
    Each write is of the version it names, and raises a `WriteError` when nothing was written.

    `FileChangedError`: it has another by now. `SeenByOthersError`, `VersionsFullError`. `WriteRefusedError`: not there.
    """

    async def inside(self, folder: str) -> tuple[FileInFolder, ...] | None:
        """All that is under it, whole. None: there is no such folder, or not for Jess."""
        ...

    async def make_folder(self, name: str, inside: str | None, key: str | None = None) -> str:
        """`inside`: None is the top of the account's own. `key`: the one made with it before, if it is still there."""
        ...

    async def add(self, name: str, folder: str, content: bytes) -> FileInFolder: ...

    async def save(self, file_id: str, was: str, content: bytes) -> FileInFolder:
        """A new version. It is kept for good, as is the one before."""
        ...

    async def rename(self, file_id: str, was: str, name: str, folder: str) -> FileInFolder: ...

    async def remove(self, file_id: str, was: str) -> None:
        """To the trash, where the provider keeps it a while."""
        ...

    async def put_back(self, file_id: str) -> None:
        """Out of the trash."""
        ...

    async def versions(self, file_id: str) -> tuple[FileVersion, ...]:
        """Those the provider still has, the oldest first."""
        ...

    async def read(self, file: FileInFolder, version: str) -> bytes | None:
        """What it held in this version, as text for the provider's own document as it is now. None: not there."""
        ...

    async def comments(self, file_id: str) -> tuple[FileComment, ...] | None: ...
