"""
The files of a project in a folder of Google Drive, from the Drive API (tech §4.9).

`secrets` writes each of Google's requests from what is asked here (`jess_secrets.google.drive_projects`), only in a
folder a project keeps its files in. What it answers by itself is in `shared.drive_project_contract`.
"""

import base64
from datetime import datetime
from http import HTTPStatus
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel, Field

from jess.providers.files import MOST_BYTES, NAME_LENGTH, FileChangedError, FileTooLargeError, FileUnreadableError
from jess.providers.google.answers import read
from jess.providers.google.contacts import one_line
from jess.providers.link import Answer, Link
from jess.providers.problems import Api
from jess.providers.project_files import (
    CommentAnswer,
    FileComment,
    FileInFolder,
    FileVersion,
    FolderTooLargeError,
    SeenByOthersError,
    VersionsFullError,
)
from jess.providers.writing import WriteRefusedError
from shared.drive_project_contract import OTHERS_SEE, VERSIONS_FULL, KeepAction, document_version
from shared.sign_in_contract import Permission

_FILES = "https://www.googleapis.com/drive/v3/files"
_OWN = "application/vnd.google-apps."
_FOLDER = f"{_OWN}folder"
_AS_TEXT = {
    f"{_OWN}document": "text/markdown",
    f"{_OWN}presentation": "text/plain",
    # Its first sheet alone
    f"{_OWN}spreadsheet": "text/csv",
}
_COMMENT_LENGTH = 4000


class _File(BaseModel):
    id: str
    name: str = ""
    within: list[str] = []
    folder: str | None = None
    kind: str = Field(default="", alias="mimeType")
    link: str = Field(default="", alias="webViewLink")
    version: str | None = Field(default=None, alias="headRevisionId")
    modified: str = Field(default="1970-01-01T00:00:00Z", alias="modifiedTime")
    md5: str | None = Field(default=None, alias="md5Checksum")
    size: int = 0
    shared: bool = False
    drive: str | None = Field(default=None, alias="driveId")


class _Inside(BaseModel):
    files: list[_File] = []


class _Revision(BaseModel):
    id: str
    at: datetime = Field(alias="modifiedTime")
    md5: str | None = Field(default=None, alias="md5Checksum")
    size: int = 0


class _Revisions(BaseModel):
    revisions: list[_Revision] = []


class _Author(BaseModel):
    name: str = Field(default="", alias="displayName")
    me: bool = False


class _Said(BaseModel):
    id: str
    content: str = ""
    at: datetime = Field(alias="createdTime")
    author: _Author = _Author()
    deleted: bool = False


class _Quoted(BaseModel):
    value: str = ""


class _Comment(_Said):
    modified: str = Field(alias="modifiedTime")
    resolved: bool = False
    quoted: _Quoted = Field(default=_Quoted(), alias="quotedFileContent")
    replies: list[_Said] = []


class _Comments(BaseModel):
    comments: list[_Comment] = []


class GoogleProjectFiles:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def inside(self, folder: str) -> tuple[FileInFolder, ...] | None:
        answer = await self._link.get(_FILES, {"inside": folder})
        if answer.status == HTTPStatus.NOT_FOUND:
            return None
        if answer.status == HTTPStatus.CONTENT_TOO_LARGE:
            raise FolderTooLargeError
        return tuple(_stored(each) for each in self._got(answer, _Inside).files)

    async def make_folder(self, name: str, inside: str | None, key: str | None = None) -> str:
        return (await self._written(KeepAction.FOLDER, name=name, folder=inside, key=key)).external_id

    async def add(self, name: str, folder: str, content: bytes) -> FileInFolder:
        return await self._written(KeepAction.ADD, content, name=name, folder=folder)

    async def save(self, file_id: str, was: str, content: bytes) -> FileInFolder:
        return await self._written(KeepAction.SAVE, content, file=file_id, was=was)

    async def rename(self, file_id: str, was: str, name: str, folder: str) -> FileInFolder:
        return await self._written(KeepAction.RENAME, file=file_id, was=was, name=name, folder=folder)

    async def remove(self, file_id: str, was: str) -> None:
        await self._written(KeepAction.REMOVE, file=file_id, was=was)

    async def put_back(self, file_id: str) -> None:
        await self._written(KeepAction.PUT_BACK, file=file_id)

    async def versions(self, file_id: str) -> tuple[FileVersion, ...]:
        answer = await self._link.get(f"{_at(file_id)}/revisions", {})
        if answer.status == HTTPStatus.NOT_FOUND:
            return ()
        found = self._got(answer, _Revisions).revisions
        return tuple(FileVersion(id=each.id, at=each.at, md5=each.md5, size=each.size) for each in found)

    async def read(self, file: FileInFolder, version: str) -> bytes | None:
        address = _at(file.external_id)
        if not file.own_document:
            if file.size > MOST_BYTES:
                raise FileTooLargeError
            answer = await self._link.get(f"{address}/revisions/{quote(version, safe='')}", {})
        elif (as_text := _AS_TEXT.get(file.kind)) is not None:
            answer = await self._link.get(f"{address}/export", {"mimeType": as_text})
        else:
            raise FileUnreadableError
        if answer.status == HTTPStatus.NOT_FOUND:
            return None
        if answer.status != HTTPStatus.OK:
            self._got(answer, _File)
        return answer.body

    async def comments(self, file_id: str) -> tuple[FileComment, ...] | None:
        answer = await self._link.get(f"{_at(file_id)}/comments", {})
        if answer.status == HTTPStatus.NOT_FOUND:
            return None
        found = self._got(answer, _Comments).comments
        return tuple(_comment(each) for each in found if not each.deleted)

    async def _written(self, action: KeepAction, content: bytes | None = None, **what: str | None) -> FileInFolder:
        body: dict[str, Any] = {"action": action.value} | {name: each for name, each in what.items() if each}
        if content is not None:
            body["content"] = base64.b64encode(content).decode()
        answer = await self._link.send("POST", f"{_FILES}/project", {}, body)
        match answer.status:
            case HTTPStatus.PRECONDITION_FAILED:
                raise FileChangedError
            case status if status == OTHERS_SEE:
                raise SeenByOthersError
            case status if status == VERSIONS_FULL:
                raise VersionsFullError
            case HTTPStatus.BAD_REQUEST | HTTPStatus.NOT_FOUND:
                raise WriteRefusedError
        return _stored(self._got(answer, _File, Permission.DRIVE_FILES))

    def _got[T: BaseModel](self, answer: Answer, kind: type[T], needs: Permission = Permission.DRIVE_READ) -> T:
        return read(answer, kind, api=Api.FILES, needs=needs, project=self._project)


def _at(file_id: str) -> str:
    return f"{_FILES}/{quote(file_id, safe='')}"


def _stored(file: _File) -> FileInFolder:
    return FileInFolder(
        external_id=file.id,
        name=file.name,
        within=tuple(file.within),
        folder=file.folder,
        kind=file.kind,
        link=file.link,
        version=file.version or document_version(file.modified),
        own_document=file.kind.startswith(_OWN),
        modified_at=datetime.fromisoformat(file.modified),
        md5=file.md5,
        size=file.size,
        is_folder=file.kind == _FOLDER,
        others_see=file.shared or file.drive is not None,
    )


def _comment(said: _Comment) -> FileComment:
    return FileComment(
        external_id=said.id,
        version=said.modified,
        by=one_line(said.author.name, NAME_LENGTH) or "Someone",
        yours=said.author.me,
        at=said.at,
        text=said.content[:_COMMENT_LENGTH],
        about=said.quoted.value[:_COMMENT_LENGTH] or None,
        answers=tuple(
            CommentAnswer(
                by=one_line(each.author.name, NAME_LENGTH) or "Someone",
                yours=each.author.me,
                at=each.at,
                text=each.content[:_COMMENT_LENGTH],
            )
            for each in said.replies
            if not each.deleted
        ),
        resolved=said.resolved,
    )
