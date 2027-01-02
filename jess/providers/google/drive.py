"""
The files of a Google account, from the Drive API.

`secrets` holds each request to what you chose, and writes Google's own from it (`jess_secrets.google.drive`): a file
outside it is answered as one that doesn't exist.
"""

from datetime import datetime
from http import HTTPStatus
from urllib.parse import quote

from pydantic import BaseModel, Field

from jess.providers.files import (
    MOST_BYTES,
    NAME_LENGTH,
    FileChangedError,
    FileTooLargeError,
    FileUnreadableError,
    OfEvent,
    StoredFile,
    WrittenFile,
)
from jess.providers.google.answers import read
from jess.providers.google.contacts import one_line
from jess.providers.link import Answer, Link
from jess.providers.problems import Api
from jess.providers.writing import WriteRefusedError
from shared.drive_contract import ChangeRequest, DriveAction, FileChange, FolderCount
from shared.drive_project_contract import document_version
from shared.sign_in_contract import Permission

_FILES = "https://www.googleapis.com/drive/v3/files"
_EVENTS = "https://www.googleapis.com/calendar/v3/calendars"
_OWN = "application/vnd.google-apps."
_FOLDER = f"{_OWN}folder"
# Google's own documents, and what each is read as
_AS_TEXT = {
    f"{_OWN}document": "text/plain",
    f"{_OWN}presentation": "text/plain",
    # Its first sheet alone
    f"{_OWN}spreadsheet": "text/csv",
}
_NEEDS = {DriveAction.CREATE: Permission.DRIVE_FILES, DriveAction.ANSWER: Permission.DRIVE_FILES}


class _Shortcut(BaseModel):
    target: str = Field(alias="targetId")


class _File(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    name: str = ""
    kind: str = Field(default="", alias="mimeType")
    link: str = Field(default="", alias="webViewLink")
    modified_at: datetime | None = Field(default=None, alias="modifiedTime")
    version: str = ""
    size: int = 0
    shared: bool = False
    drive: str | None = Field(default=None, alias="driveId")
    yours: bool = Field(default=False, alias="ownedByMe")
    made: bool = Field(default=False, alias="madeByJess")
    shortcut: _Shortcut | None = Field(default=None, alias="shortcutDetails")


class _Found(BaseModel):
    files: list[_File] = []


class _Attached(BaseModel):
    file: str = Field(default="", alias="fileId")


class _Event(BaseModel):
    attachments: list[_Attached] = []


class _Changed(BaseModel):
    id: str
    version: str | None = Field(default=None, alias="headRevisionId")
    # None: Google answered with what isn't the file
    modified: str | None = Field(default=None, alias="modifiedTime")
    md5: str | None = Field(default=None, alias="md5Checksum")


class GoogleDrive:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def try_reading(self) -> None:
        self._got(await self._link.get(_FILES, {"q": "trashed = false and name = 'Jess'"}), _Found)

    async def search(self, words: str) -> tuple[StoredFile, ...]:
        quoted = words.replace("\\", "\\\\").replace("'", "\\'")
        asked = {"q": f"trashed = false and fullText contains '{quoted}'"}
        return tuple(_stored(each) for each in self._got(await self._link.get(_FILES, asked), _Found).files)

    async def attached_to(self, event: OfEvent) -> tuple[str, ...]:
        address = f"{_EVENTS}/{quote(event.calendar, safe='')}/events/{quote(event.event, safe='')}"
        answer = await self._link.get(address, {"fields": "attachments(fileId)"})
        if answer.status == HTTPStatus.NOT_FOUND:
            return ()
        found = read(answer, _Event, api=Api.CALENDARS, needs=Permission.EVENTS_READ, project=self._project)
        return tuple(each.file for each in found.attachments if each.file)

    async def find(self, file_id: str, event: OfEvent | None = None) -> StoredFile | None:
        answer = await self._link.get(f"{_FILES}/{quote(file_id, safe='')}", _of(event))
        return None if answer.status == HTTPStatus.NOT_FOUND else _stored(self._got(answer, _File))

    async def read(self, file: StoredFile, event: OfEvent | None = None) -> bytes | None:
        as_text = _AS_TEXT.get(file.kind)
        if as_text is None and file.kind.startswith(_OWN):
            raise FileUnreadableError
        if file.size > MOST_BYTES:
            raise FileTooLargeError
        address = f"{_FILES}/{quote(file.external_id, safe='')}"
        if as_text is None:
            answer = await self._link.get(address, {"alt": "media"} | _of(event))
        else:
            answer = await self._link.get(f"{address}/export", {"mimeType": as_text} | _of(event))
        if answer.status == HTTPStatus.NOT_FOUND:
            return None
        if answer.status != HTTPStatus.OK:
            self._got(answer, _File)
        return answer.body

    async def count(self, folder_id: str) -> FolderCount | None:
        answer = await self._link.get(_FILES, {"within": folder_id})
        return None if answer.status == HTTPStatus.NOT_FOUND else self._got(answer, FolderCount)

    async def change(self, change: FileChange, text: str | None) -> WrittenFile | None:
        """The version goes with the effect, and `secrets` compares it: Google has no such check."""
        body = ChangeRequest(change=change, text=text).model_dump(mode="json", exclude_none=True)
        answer = await self._link.send("POST", _FILES, {}, body)
        if answer.status == HTTPStatus.PRECONDITION_FAILED:
            raise FileChangedError
        if answer.status in {HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND}:
            raise WriteRefusedError
        file = self._got(answer, _Changed, _NEEDS.get(change.action, Permission.DRIVE_WRITE))
        if file.modified is None:
            return None
        version = file.version or document_version(file.modified)
        return WrittenFile(external_id=file.id, version=version, md5=file.md5)

    def _got[T: BaseModel](self, answer: Answer, kind: type[T], needs: Permission = Permission.DRIVE_READ) -> T:
        return read(answer, kind, api=Api.FILES, needs=needs, project=self._project)


def _of(event: OfEvent | None) -> dict[str, str]:
    return {} if event is None else {"calendar": event.calendar, "event": event.event}


def _stored(file: _File) -> StoredFile:
    return StoredFile(
        external_id=file.id,
        name=one_line(file.name, NAME_LENGTH) or "Untitled",
        kind=file.kind,
        link=file.link,
        modified_at=file.modified_at,
        version=file.version,
        size=file.size,
        is_folder=file.kind == _FOLDER,
        shared=file.shared or file.drive is not None,
        yours=file.yours,
        made_by_jess=file.made,
        leads_to=file.shortcut.target if file.shortcut else None,
    )
