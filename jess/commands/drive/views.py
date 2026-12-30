"""A file in Drive, as a tool names it and gives it. Its name and its words are someone else's, whoever owns it."""

from datetime import datetime
from uuid import UUID

from jess.commands.effects.emails import FrozenData
from jess.providers.files import StoredFile
from shared.drive_contract import FileId


class FileRef(FrozenData):
    """A file of an account, by the provider's id."""

    connection_id: UUID
    file_id: FileId


class DriveFile(FrozenData):
    file: FileRef
    name: str
    # Its media type, or Google's own name for it
    kind: str
    # Its page, to give the user
    link: str
    modified_at: datetime | None
    is_folder: bool
    # Others see it
    shared: bool
    made_by_jess: bool
    # Files you own may hold anyone's words too: a paper you saved, or the notes of a meeting
    untrusted: bool = True

    @classmethod
    def of(cls, connection_id: UUID, file: StoredFile) -> DriveFile:
        return cls(
            file=FileRef(connection_id=connection_id, file_id=file.external_id),
            name=file.name,
            kind=file.kind,
            link=file.link,
            modified_at=file.modified_at,
            is_folder=file.is_folder,
            shared=file.shared or not file.yours,
            made_by_jess=file.made_by_jess,
        )


class DrivePassage(FrozenData):
    """A passage of a file, as it is there now."""

    position: int
    label: str
    text: str
    untrusted: bool = True
