"""
The only requests the broker sends to Drive (tech §5.1, D184), each held to what you chose (`drive_limits`).

- a file's name, kind and page; what is in it, as it is or as text for Google's own documents;
- a search, whose results are only those `jess` may read. It says neither how many it left out, nor that it did;
- how many files are in a folder it may read (`drive_counts`);
- all that is in a folder, a file's versions and its comments (`drive_inside`);
- what a project's files need, in its folder alone (`drive_projects`);
- one change to one file, only as the very effect that something allows (`drive_writes`).

What is sent is written here: of what `jess` asks, only the file, the words and the event it names are taken. A file
outside the limit gets the same answer as one that doesn't exist.
"""

import json
import re
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import httpx2
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.allowlist import CALENDAR_HOST, Address
from jess_secrets.google.drive_counts import counted
from jess_secrets.google.drive_inside import comments_of, listed, revisions_of
from jess_secrets.google.drive_limits import (
    FIELDS,
    FILES,
    Choices,
    DriveChoices,
    EventNamed,
    File,
    Limits,
    LookupFailedError,
    body_of,
    file_in,
    shown,
)
from jess_secrets.google.drive_projects import kept
from jess_secrets.google.drive_writes import written
from shared.core.logging import get_logger
from shared.drive_contract import KeepDrive
from shared.forward_contract import ForwardRequest, ForwardResponse

_ID = re.compile(r"[A-Za-z0-9_-]{1,200}")
_EVENT_NAME = re.compile(r"[A-Za-z0-9_-]{1,1024}")
_CALENDAR = re.compile(r"(?!\.{1,2}$)[A-Za-z0-9._@#+&'=~!-]{1,255}")
_FILES = ("drive", "v3", "files")
_EVENT = frozenset({"calendar", "event"})
_LIST = Address(CALENDAR_HOST, _FILES, frozenset({"q"}))
_WITHIN = Address(CALENDAR_HOST, _FILES, frozenset({"within"}))
_FILE = Address(CALENDAR_HOST, (*_FILES, _ID), _EVENT | {"alt"})
_EXPORT = Address(CALENDAR_HOST, (*_FILES, _ID, "export"), _EVENT | {"mimeType"})
_INSIDE = Address(CALENDAR_HOST, _FILES, frozenset({"inside"}))
_REVISIONS = Address(CALENDAR_HOST, (*_FILES, _ID, "revisions"), frozenset())
_REVISION = Address(CALENDAR_HOST, (*_FILES, _ID, "revisions", _ID), frozenset())
_COMMENTS = Address(CALENDAR_HOST, (*_FILES, _ID, "comments"), frozenset())
_BESIDE = (_REVISIONS, _REVISION, _COMMENTS)
# No address of Google's: what it asks for is in its body
_KEEP = Address(CALENDAR_HOST, (*_FILES, "project"), frozenset())
_CHANGE = Address(CALENDAR_HOST, _FILES, frozenset())
# What Google's own documents are read as
_AS = frozenset({"text/plain", "text/csv", "text/markdown"})
_HEADERS = frozenset({"accept", "content-type"})
# A page of a search, how many it may read, and how many files it gives at most
_PAGE, _MOST_PAGES, _FOUND = 50, 6, 50

# Sends a request of `secrets`' own with the account's access
type Send = Callable[[str, str, bytes, str | None], Awaitable[ForwardResponse]]


class _Page(BaseModel):
    files: list[dict[str, Any]] = []
    following: str | None = Field(default=None, alias="nextPageToken")


def is_drive(url: httpx2.URL) -> bool:
    return url.host == CALENDAR_HOST and url.path.startswith(("/drive/", "/upload/"))


class Drive:
    def __init__(self, choices: Choices) -> None:
        self._choices = choices

    @classmethod
    def of(cls, vault: Path) -> Drive:
        return cls(DriveChoices(vault))

    async def keep(self, asked: KeepDrive) -> None:
        assert isinstance(self._choices, DriveChoices)  # noqa: S101 - the self-check's own never keeps one
        await run_in_threadpool(self._choices.keep, asked)

    async def answer(self, request: ForwardRequest, url: httpx2.URL, send: Send) -> ForwardResponse:
        """
        What Google says to a request that is listed and within the limit. Raises `RefusedAddressError` otherwise.

        When Google doesn't say where a file is, its failure is the answer: neither "not there", nor part of a search.
        """
        try:
            return await self._answer(request, url, send)
        except LookupFailedError as error:
            return error.answer

    async def _answer(self, request: ForwardRequest, url: httpx2.URL, send: Send) -> ForwardResponse:
        if not {name.lower() for name in request.headers} <= _HEADERS:
            raise RefusedAddressError
        choice = await run_in_threadpool(self._choices.of, request.user, request.connection)
        projects = await run_in_threadpool(self._choices.projects, request.user, request.connection)
        limits = Limits(choice, request.user, lambda address: send("GET", address, b"", None), projects)
        if request.method == "POST" and (_CHANGE.allows(url) or _KEEP.allows(url)):
            return await (written if _CHANGE.allows(url) else kept)(request, limits, send)
        if request.method != "GET" or request.body:
            raise RefusedAddressError
        asked = _asked(url)
        if _LIST.allows(url) and asked.get("q"):
            try:
                return await _search(asked["q"], limits, send)
            except ValidationError:
                # Without its cause, which quotes names
                raise RefusedAddressError from None
        if _WITHIN.allows(url) or _INSIDE.allows(url):
            return await _in_folder(asked, limits)
        if any(each.allows(url) for each in _BESIDE):
            return await _beside(url, limits, send)
        if _FILE.allows(url) or _EXPORT.allows(url):
            return await _read(url, asked, limits, send)
        raise RefusedAddressError


async def _in_folder(asked: dict[str, str], limits: Limits) -> ForwardResponse:
    """How many files are in it, or which."""
    folder_id = asked.get("within") or asked.get("inside") or ""
    if not _ID.fullmatch(folder_id):
        raise RefusedAddressError
    folder = await limits.find(folder_id)
    if folder is None or not folder.is_folder or not await limits.lets_read(folder):
        return not_there()
    return await (counted(folder.id, limits.ask) if "within" in asked else listed(folder, limits))


def _asked(url: httpx2.URL) -> dict[str, str]:
    pairs = parse_qsl(url.raw_path.decode("ascii").partition("?")[2], keep_blank_values=True)
    if len(dict(pairs)) != len(pairs):
        raise RefusedAddressError
    return dict(pairs)


async def _read(url: httpx2.URL, asked: dict[str, str], limits: Limits, send: Send) -> ForwardResponse:
    file_id = url.path.split("/")[4]
    event = None
    if _EVENT & asked.keys():
        event = EventNamed(asked.get("calendar", ""), asked.get("event", ""))
        if not _CALENDAR.fullmatch(event.calendar) or not _EVENT_NAME.fullmatch(event.event):
            raise RefusedAddressError
    content = _content_of(url, asked, file_id)
    about = await send("GET", f"{FILES}/{file_id}?fields={FIELDS}&supportsAllDrives=true", b"", None)
    file = file_in(about)
    if file is None or file.id != file_id or not await limits.lets_read(file, event):
        if file is not None:
            get_logger().warning("Refused a file outside what you let Jess see")
        return not_there()
    if content is None:
        return _answer(shown(json.loads(about.body), limits, file))
    if file.is_folder or file.shortcut is not None:
        raise RefusedAddressError
    return await send("GET", content, b"", None)


async def _beside(url: httpx2.URL, limits: Limits, send: Send) -> ForwardResponse:
    """A file's versions, what was in one, or its comments."""
    file_id, *what = url.path.split("/")[4:]
    file = await limits.find(file_id)
    if file is None or file.is_folder or not await limits.lets_read(file) or file.shortcut is not None:
        return not_there()
    match what:
        case ["comments"]:
            return await comments_of(file_id, limits.ask)
        case ["revisions"]:
            return await revisions_of(file_id, limits.ask)
        case _:
            return await send("GET", f"{FILES}/{file_id}/revisions/{what[-1]}?alt=media", b"", None)


def _content_of(url: httpx2.URL, asked: dict[str, str], file_id: str) -> str | None:
    """Where what is in the file is. None: it is only asked about."""
    if url.path.endswith("/export"):
        if asked.get("mimeType") not in _AS:
            raise RefusedAddressError
        return str(httpx2.URL(f"{FILES}/{file_id}/export", params={"mimeType": asked["mimeType"]}))
    if "alt" not in asked:
        return None
    if asked["alt"] != "media":
        raise RefusedAddressError
    return f"{FILES}/{file_id}?alt=media&supportsAllDrives=true"


async def _search(words: str, limits: Limits, send: Send) -> ForwardResponse:
    """Google's pages are read here, as one with fewer files than asked for would tell that some were left out."""
    found: list[dict[str, Any]] = []
    given = {
        "q": words,
        "fields": f"nextPageToken,files({FIELDS})",
        "pageSize": str(_PAGE),
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    for _ in range(_MOST_PAGES):
        answer = await send("GET", str(httpx2.URL(FILES, params=given)), b"", None)
        if answer.status == HTTPStatus.NOT_FOUND:
            # The words may name a folder: Google would say whether it exists
            break
        if (content := body_of(answer)) is None:
            return answer
        page = _Page.model_validate_json(content)
        for raw in page.files:
            file = File.model_validate(raw)
            if await limits.lets_read(file):
                found.append(shown(raw, limits, file))
        if len(found) >= _FOUND or page.following is None:
            break
        given["pageToken"] = page.following
    return _answer({"files": found[:_FOUND]})


def not_there() -> ForwardResponse:
    """What Google says of a file that doesn't exist, whether it does or not."""
    error = {"code": 404, "message": "File not found", "errors": [{"domain": "global", "reason": "notFound"}]}
    return _answer({"error": error}, HTTPStatus.NOT_FOUND)


def _answer(content: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> ForwardResponse:
    return ForwardResponse.model_construct(status=status, headers=[], body=json.dumps(content).encode())
