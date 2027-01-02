"""
The writes a project's files need in Drive (tech §4.9, §5.1, D221), which ask nothing: they touch only you, and lose nothing.

So here, whatever `jess` says: a file is in a folder a project keeps its files in, or the folder is Jess's to make; others
see neither; each save is a new version, which Google keeps for good, as it then does the one before. A run never puts a
file you made in the trash. Anything else is an effect (`drive_writes`).
"""

import json
import mimetypes
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import httpx2
from pydantic import BaseModel, Field, ValidationError

from jess_secrets.errors import NoAnswerError, RefusedAddressError
from jess_secrets.google.drive_inside import revisions_of
from jess_secrets.google.drive_limits import FIELDS, FILES, FOLDER, MARK, File, Limits, body_of, file_in, shown
from jess_secrets.google.drive_writes import UPLOAD, parts
from shared.drive_project_contract import (
    MOST_KEPT_BYTES,
    MOST_KEPT_VERSIONS,
    OTHERS_SEE,
    VERSIONS_FULL,
    KeepAction,
    KeepFile,
)
from shared.forward_contract import ForwardRequest, ForwardResponse

if TYPE_CHECKING:
    from jess_secrets.google.drive import Send

_OWN = "application/vnd.google-apps."
_JSON = "application/json; charset=UTF-8"
_ANSWERED = f"fields={FIELDS}&supportsAllDrives=true"
# Beside the mark, on a folder Jess makes once
_KEY = "jessFolder"
_ANY_KIND = "application/octet-stream"


class _Revision(BaseModel):
    id: str
    kept: bool = Field(default=False, alias="keepForever")


class _Found(BaseModel):
    files: list[dict[str, Any]] = []


class _Revisions(BaseModel):
    revisions: list[_Revision] = []


async def kept(request: ForwardRequest, limits: Limits, send: Send) -> ForwardResponse:
    """Google's answer, the file as `jess` gets any. Raises `RefusedAddressError` for a file or a place that isn't a project's."""
    asked = _asked(request)
    file = None if asked.file is None else await _file(asked, limits, in_run=request.run is not None)
    folder = None if asked.folder is None else await _project_folder(asked.folder, limits)
    if any(each is not None and each.others_see for each in (file, folder)):
        return _said(OTHERS_SEE)
    if file is not None and asked.was is not None and file.content_version != asked.was:
        return _said(HTTPStatus.PRECONDITION_FAILED)
    if asked.action is KeepAction.SAVE and file is not None:
        stopped = await _keep_before(file, limits, send)
        if stopped is not None:
            return stopped
    if asked.key is not None and (there := await _made_before(asked, limits)) is not None:
        return there
    answer = await send(*_written(asked, file, str(request.user)))
    if (made := file_in(answer) if answer.status == HTTPStatus.OK else None) is None:
        return answer
    body = json.dumps(shown(json.loads(answer.body), limits, made)).encode()
    return ForwardResponse.model_construct(status=HTTPStatus.OK, headers=[], body=body)


async def _made_before(asked: KeepFile, limits: Limits) -> ForwardResponse | None:
    """The folder of this key, should what asked for it have been cut short, or forgotten. None: there is none."""
    query = f"trashed = false and appProperties has {{ key='{_KEY}' and value='{asked.key}' }}"
    answer = await limits.ask(str(httpx2.URL(FILES, params={"q": query, "fields": f"files({FIELDS})"})))
    if (content := body_of(answer)) is None:
        return answer
    for raw in _Found.model_validate_json(content).files:
        folder = File.model_validate(raw)
        if folder.is_folder and limits.is_made(folder) and not folder.trashed:
            body = json.dumps(shown(raw, limits, folder)).encode()
            return ForwardResponse.model_construct(status=HTTPStatus.OK, headers=[], body=body)
    return None


def _asked(request: ForwardRequest) -> KeepFile:
    if request.effect is not None:
        raise RefusedAddressError
    try:
        asked = KeepFile.model_validate_json(request.body)
    except ValidationError:
        # Without its cause, which quotes the file
        raise RefusedAddressError from None
    if len(asked.content or b"") > MOST_KEPT_BYTES:
        raise RefusedAddressError
    return asked


async def _file(asked: KeepFile, limits: Limits, *, in_run: bool) -> File:
    file = await limits.find(asked.file or "")
    back = asked.action is KeepAction.PUT_BACK
    if file is None or file.is_folder or file.shortcut is not None or file.trashed != back:
        raise RefusedAddressError
    # Google keeps no version of its own documents for good
    if file.kind.startswith(_OWN) and asked.action is KeepAction.SAVE:
        raise RefusedAddressError
    if asked.action is KeepAction.REMOVE and in_run and not limits.is_made(file):
        raise RefusedAddressError
    if not await limits.in_project(file.model_copy(update={"trashed": False})):
        raise RefusedAddressError
    return file


async def _project_folder(folder_id: str, limits: Limits) -> File:
    folder = await limits.find(folder_id)
    if folder is None or not folder.is_folder or folder.trashed or not await limits.in_project(folder):
        raise RefusedAddressError
    return folder


async def _keep_before(file: File, limits: Limits, send: Send) -> ForwardResponse | None:
    """The version before is kept for good, whoever made it. What stops the save, None when it may go."""
    answer = await revisions_of(file.id, limits.ask)
    if answer.status != HTTPStatus.OK:
        return answer
    try:
        revisions = _Revisions.model_validate_json(answer.body).revisions
    except ValidationError:
        raise NoAnswerError from None
    last = next((each for each in revisions if each.id == file.head), None)
    if last is None:
        raise NoAnswerError
    # With the one before, and the new one
    if sum(each.kept for each in revisions) + (not last.kept) + 1 > MOST_KEPT_VERSIONS:
        return _said(VERSIONS_FULL)
    if last.kept:
        return None
    address = f"{FILES}/{file.id}/revisions/{file.head}?fields=id"
    answer = await send("PATCH", address, b'{"keepForever": true}', _JSON)
    return None if answer.status == HTTPStatus.OK else answer


def _written(asked: KeepFile, file: File | None, user: str) -> tuple[str, str, bytes, str]:
    """Google's own request: its method, its address, its body and the body's kind."""
    about: dict[str, Any] = {} if asked.name is None else {"name": asked.name}
    at = f"{FILES}/{asked.file}?{_ANSWERED}"
    marks = {MARK: user} | ({_KEY: asked.key} if asked.key else {})
    new = about | {"appProperties": marks} | ({"parents": [asked.folder]} if asked.folder else {})
    match asked.action:
        case KeepAction.FOLDER:
            return "POST", f"{FILES}?{_ANSWERED}", json.dumps(new | {"mimeType": FOLDER}).encode(), _JSON
        case KeepAction.ADD:
            kind = mimetypes.guess_type(asked.name or "")[0] or _ANY_KIND
            body, multipart = parts(new | {"mimeType": kind}, asked.content or b"", kind)
            return "POST", f"{UPLOAD}?uploadType=multipart&keepRevisionForever=true&{_ANSWERED}", body, multipart
        case KeepAction.SAVE:
            body, multipart = parts({}, asked.content or b"", (file.kind if file else "") or _ANY_KIND)
            address = f"{UPLOAD}/{asked.file}?uploadType=multipart&keepRevisionForever=true&{_ANSWERED}"
            return "PATCH", address, body, multipart
        case KeepAction.RENAME:
            parents = file.parents if file else []
            moved = parents != [asked.folder]
            places = {"addParents": asked.folder or "", "removeParents": ",".join(parents)} if moved else {}
            return "PATCH", str(httpx2.URL(at).copy_merge_params(places)), json.dumps(about).encode(), _JSON
        case KeepAction.REMOVE:
            return "PATCH", at, b'{"trashed": true}', _JSON
        case KeepAction.PUT_BACK:
            return "PATCH", at, b'{"trashed": false}', _JSON


def _said(status: int) -> ForwardResponse:
    return ForwardResponse.model_construct(status=status, headers=[], body=b"")
