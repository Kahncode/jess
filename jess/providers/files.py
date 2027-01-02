"""Files kept at a provider (tech §5.1): found, read and changed where they are. An adapter is held to what you chose."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from jess.providers.writing import WriteError
from shared.drive_contract import FileChange, FolderCount

# Of what is in one file: the broker of `secrets` passes on no more
MOST_BYTES = 10 * 1024 * 1024
NAME_LENGTH = 200


class FileTooLargeError(Exception):
    """Larger than is read at once. The rest can still be."""


class FileUnreadableError(Exception):
    """Of a kind that holds no text, such as a folder or a form."""


class FileChangedError(WriteError):
    """It isn't the version the change was for."""


class StoredFile(BaseModel):
    """A file as its provider lists it. Its name may be anyone's words."""

    model_config = ConfigDict(frozen=True)
    external_id: str
    name: str
    # Its media type, or the provider's own name for it
    kind: str
    # Its page
    link: str
    modified_at: datetime | None
    # A new one at each change
    version: str
    # In bytes, 0 when the provider doesn't say
    size: int = 0
    is_folder: bool = False
    # Others see it, or it is someone else's
    shared: bool = False
    yours: bool = True
    made_by_jess: bool = False
    # Of a shortcut: the file it leads to
    leads_to: str | None = None


class WrittenFile(BaseModel):
    """A file once it was written. `version`: of what is in it, as `jess.providers.project_files` names it."""

    model_config = ConfigDict(frozen=True)
    external_id: str
    version: str
    md5: str | None = None


@dataclass(frozen=True)
class OfEvent:
    """An event a file is attached to, by the provider's ids. `calendar`: `primary` for the main one."""

    calendar: str
    event: str


class FilesProvider(Protocol):
    async def try_reading(self) -> None:
        """One request, to know that it works."""
        ...

    async def search(self, words: str) -> tuple[StoredFile, ...]:
        """By name and by what is in them, the best first. Those Jess may read, whether others match or not."""
        ...

    async def attached_to(self, event: OfEvent) -> tuple[str, ...]:
        """The ids of the files attached to it. Whether each may be read, `find` says."""
        ...

    async def find(self, file_id: str, event: OfEvent | None = None) -> StoredFile | None:
        """`event`: one it is attached to, when that is why it may be read. None: it isn't there, or not for Jess."""
        ...

    async def read(self, file: StoredFile, event: OfEvent | None = None) -> bytes | None:
        """What is in it, as text for the provider's own documents. None: as above."""
        ...

    async def count(self, folder_id: str) -> FolderCount | None:
        """How many files are in a folder, however deep. None: as above."""
        ...

    async def change(self, change: FileChange, text: str | None) -> WrittenFile | None:
        """
        Make this one change, of the version it was allowed for. The file after it, None when it was only shared or answered on.

        Raises `FileChangedError` when it is another version, `WriteRefusedError` when it may not be made.
        """
        ...
