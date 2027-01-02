"""
The only changes the broker makes in Drive (tech §5.1, D184): one file at a time, never a folder, each an effect.

`jess_secrets.effects` checks that something allows the effect. Here, that the request is that very effect, on a file
and in a folder Jess may write in, at the version you saw, and whether others see it. What others see, sharing and
deleting go only with your yes to that change, never by a rule. Google's request is then written here. No request
deletes for good: a deleted file is in the trash.
"""

import json
from http import HTTPStatus
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import httpx2
from pydantic import BaseModel, Field, ValidationError

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.allowlist import CALENDAR_HOST
from jess_secrets.google.drive_limits import FILES, MARK, File, Limits
from shared.drive_contract import ALWAYS_ASKED, ChangeRequest, DriveAction, FileChange, FileKind, digest_of_text
from shared.effect_contract import Claim, address_key
from shared.forward_contract import ForwardRequest, ForwardResponse

if TYPE_CHECKING:
    from jess_secrets.google.drive import Send

UPLOAD = f"https://{CALENDAR_HOST}/upload/drive/v3/files"
_DOCUMENT = "application/vnd.google-apps.document"
_MARKDOWN = "text/markdown"
_KEPT = "&keepRevisionForever=true"
_JSON = "application/json; charset=UTF-8"
_ANSWERED = "fields=id,modifiedTime,headRevisionId,md5Checksum&supportsAllDrives=true"


class _Thread(BaseModel):
    """A comment, whose time changes with each answer to it."""

    id: str
    modified: str = Field(default="", alias="modifiedTime")
    deleted: bool = False


async def written(request: ForwardRequest, limits: Limits, send: Send) -> ForwardResponse:
    """Google's answer to the change. Raises `EffectNotAllowedError` without what allows it, `RefusedAddressError` when it is another."""
    change, text = _named(request.body, request.effect)
    effect = request.effect
    assert effect is not None  # noqa: S101 - `_named`
    file = await _of(change.file, limits)
    folder = await _of(change.folder, limits)
    if change.folder is not None and (folder is None or not folder.is_folder):
        raise RefusedAddressError
    if change.file is not None and (file is None or file.is_folder or file.shortcut is not None):
        raise RefusedAddressError
    if change.comment is not None and file is not None:
        return await _answered(change, text, file, effect, send)
    seen = any(each is not None and each.others_see for each in (file, folder))
    if effect.reaches_others != (seen or change.action is DriveAction.SHARE):
        raise RefusedAddressError
    if (seen or change.action in ALWAYS_ASKED) and effect.grant is None:
        raise EffectNotAllowedError
    if file is not None and file.version != effect.version:
        # As Google would answer, if it checked. What changes between this read and the write isn't seen
        return ForwardResponse.model_construct(status=HTTPStatus.PRECONDITION_FAILED, headers=[], body=b"")
    return await _sent(change, text, file, request.user, send)


def _named(body: bytes, effect: Claim | None) -> tuple[FileChange, str]:
    """The request is the effect: this change and this text."""
    if effect is None or effect.file is None:
        raise EffectNotAllowedError
    try:
        asked = ChangeRequest.model_validate_json(body)
    except ValidationError:
        # Without its cause, which quotes the text
        raise RefusedAddressError from None
    change, text = asked.change, asked.text
    to = (address_key(change.to),) if change.to else ()
    if (
        change != effect.file
        or (effect.action, effect.target, effect.recipients) != (change.action, change.target, to)
        or change.text != (None if text is None else digest_of_text(text))
        or (effect.version is None) != (change.action is DriveAction.CREATE)
    ):
        raise RefusedAddressError
    return change, text or ""


async def _of(file_id: str | None, limits: Limits) -> File | None:
    """The file or folder, which Jess may write in. Raises `RefusedAddressError`, whether it exists or not."""
    if file_id is None:
        return None
    found = await limits.find(file_id)
    if found is None or found.id != file_id or found.trashed:
        raise RefusedAddressError
    if not await limits.lets_write(found) and not await limits.in_project(found):
        raise RefusedAddressError
    return found


async def _sent(change: FileChange, text: str, file: File | None, user: UUID, send: Send) -> ForwardResponse:
    match change.action:
        case DriveAction.CREATE:
            return await _create(change, text, user, send)
        case DriveAction.CHANGE:
            assert file is not None  # noqa: S101 - `FileChange` names one
            if file.kind != _DOCUMENT and not file.kind.startswith("text/"):
                raise RefusedAddressError
            kind, kept = (_MARKDOWN, "") if file.kind == _DOCUMENT else (file.kind, _KEPT)
            body, multipart = parts({}, text.encode(), f"{kind}; charset=UTF-8")
            return await send("PATCH", f"{UPLOAD}/{file.id}?uploadType=multipart&{_ANSWERED}{kept}", body, multipart)
        case DriveAction.MOVE:
            assert file is not None  # noqa: S101 - as above
            places = {"addParents": change.folder or "", "removeParents": ",".join(file.parents)}
            address = str(httpx2.URL(f"{FILES}/{file.id}?{_ANSWERED}").copy_merge_params(places))
            return await send("PATCH", address, b"{}", _JSON)
        case DriveAction.SHARE:
            allowed = {"type": "user", "role": change.role, "emailAddress": change.to}
            address = f"{FILES}/{change.file}/permissions?sendNotificationEmail=true&supportsAllDrives=true"
            return await send("POST", address, json.dumps(allowed).encode(), _JSON)
        case DriveAction.DELETE:
            return await send("PATCH", f"{FILES}/{change.file}?{_ANSWERED}", b'{"trashed": true}', _JSON)
        case DriveAction.ANSWER:
            raise RefusedAddressError  # `_answered` writes it


async def _answered(change: FileChange, text: str, file: File, effect: Claim, send: Send) -> ForwardResponse:
    """In the thread of a comment, at the version of it you saw: whoever sees the file reads it."""
    if effect.reaches_others != file.others_see or not text:
        raise RefusedAddressError
    if file.others_see and effect.grant is None:
        raise EffectNotAllowedError
    address = f"{FILES}/{file.id}/comments/{change.comment}"
    found = await send("GET", f"{address}?fields=id,modifiedTime,deleted", b"", None)
    if found.status == HTTPStatus.NOT_FOUND:
        raise RefusedAddressError
    if found.status != HTTPStatus.OK:
        return found
    thread = _Thread.model_validate_json(found.body)
    if thread.deleted or thread.id != change.comment:
        raise RefusedAddressError
    if thread.modified != effect.version:
        return ForwardResponse.model_construct(status=HTTPStatus.PRECONDITION_FAILED, headers=[], body=b"")
    return await send("POST", f"{address}/replies?fields=id", json.dumps({"content": text}).encode(), _JSON)


async def _create(change: FileChange, text: str, user: UUID, send: Send) -> ForwardResponse:
    document = change.kind is FileKind.DOCUMENT
    about: dict[str, Any] = {
        "name": change.name,
        "mimeType": _DOCUMENT if document else "text/plain",
        "appProperties": {MARK: str(user)},
    }
    if change.folder is not None:
        about["parents"] = [change.folder]
    body, multipart = parts(about, text.encode(), f"{_MARKDOWN if document else 'text/plain'}; charset=UTF-8")
    kept = "" if document else _KEPT
    return await send("POST", f"{UPLOAD}?uploadType=multipart&{_ANSWERED}{kept}", body, multipart)


def parts(about: dict[str, Any], content: bytes, kind: str) -> tuple[bytes, str]:
    """What the file is, then what is in it, in one request."""
    edge = f"jess-{uuid4().hex}"
    before = f"--{edge}\r\nContent-Type: {_JSON}\r\n\r\n{json.dumps(about)}\r\n--{edge}\r\nContent-Type: {kind}\r\n\r\n"
    return before.encode() + content + f"\r\n--{edge}--\r\n".encode(), f"multipart/related; boundary={edge}"
