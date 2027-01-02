"""
What a project's files are in Drive (tech §4.9): all that is in its folder, the versions of a file, and its comments.

Google's pages are read here and given as one answer: whole, or Google's own failure. A part would read as files that
are gone. Each file says the folders it is under, from the project's, and nothing of where that one is.
"""

import json
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any

import httpx2
from pydantic import BaseModel, Field, ValidationError

from jess_secrets.errors import NoAnswerError
from jess_secrets.google.drive_limits import FIELDS, FILES, Ask, File, Limits, body_of, shown
from shared.forward_contract import ForwardResponse

# Google's most for a page, and how many folders one request names
_PAGE, _FOLDERS = 1000, 40
# Requests for one answer
_MOST_ASKS = 100
_COMMENT_PAGE = 100
_AUTHOR = "author(displayName,me)"
_COMMENTS = (
    f"nextPageToken,comments(id,content,createdTime,modifiedTime,resolved,deleted,{_AUTHOR},quotedFileContent(value),"
    f"replies(id,content,createdTime,deleted,{_AUTHOR}))"
)
_REVISIONS = "nextPageToken,revisions(id,modifiedTime,keepForever,md5Checksum,size)"


class _Page(BaseModel):
    files: list[dict[str, Any]] = []
    revisions: list[dict[str, Any]] = []
    comments: list[dict[str, Any]] = []
    following: str | None = Field(default=None, alias="nextPageToken")


class _StoppedError(Exception):
    def __init__(self, answer: ForwardResponse) -> None:
        super().__init__()
        self.answer = answer


async def listed(folder: File, limits: Limits) -> ForwardResponse:
    """Every file and folder under it that Jess may read, however deep."""
    within: dict[str, list[str]] = {folder.id: []}
    left, found, asks = [folder.id], list[dict[str, Any]](), 0
    while left:
        here, left = left[:_FOLDERS], left[_FOLDERS:]
        inside = " or ".join(f"'{each}' in parents" for each in here)
        given = {"q": f"trashed = false and ({inside})", "fields": f"nextPageToken,files({FIELDS})"}
        given |= {"supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
        try:
            raws, asks = await _all(FILES, given, lambda page: page.files, limits.ask, asks)
        except _StoppedError as stopped:
            return stopped.answer
        for raw in raws:
            file = File.model_validate(raw)
            parent = next((each for each in file.parents if each in here), None)
            if file.shortcut is not None or file.id in within or parent is None:
                continue
            if not await limits.lets_read(file):
                continue
            if file.is_folder:
                limits.know(file)
                within[file.id] = [*within[parent], str(raw.get("name", ""))]
                left.append(file.id)
            found.append(shown(raw, limits, file) | {"within": within[parent], "folder": parent})
    return _answer({"files": found})


async def revisions_of(file_id: str, ask: Ask) -> ForwardResponse:
    """The oldest first, as Google has them."""
    return await _whole(f"{FILES}/{file_id}/revisions", "revisions", _REVISIONS, ask, lambda page: page.revisions)


async def comments_of(file_id: str, ask: Ask) -> ForwardResponse:
    return await _whole(f"{FILES}/{file_id}/comments", "comments", _COMMENTS, ask, lambda page: page.comments)


async def _whole(
    address: str, name: str, fields: str, ask: Ask, of: Callable[[_Page], list[dict[str, Any]]]
) -> ForwardResponse:
    size = str(_COMMENT_PAGE) if name == "comments" else str(_PAGE)
    try:
        found, _ = await _all(address, {"fields": fields, "pageSize": size}, of, ask, 0)
    except _StoppedError as stopped:
        return stopped.answer
    return _answer({name: found})


async def _all(
    address: str,
    given: dict[str, str],
    of: Callable[[_Page], list[dict[str, Any]]],
    ask: Callable[[str], Awaitable[ForwardResponse]],
    asks: int,
) -> tuple[list[dict[str, Any]], int]:
    """Every page, and how many requests were made by now."""
    given = {"pageSize": str(_PAGE)} | given
    found = list[dict[str, Any]]()
    while True:
        if asks >= _MOST_ASKS:
            raise _StoppedError(_answer({}, HTTPStatus.CONTENT_TOO_LARGE))
        answer, asks = await ask(str(httpx2.URL(address, params=given))), asks + 1
        if (content := body_of(answer)) is None:
            raise _StoppedError(answer)
        try:
            page = _Page.model_validate_json(content)
        except ValidationError:
            # Without its cause, which quotes names
            raise NoAnswerError from None
        found += of(page)
        if page.following is None:
            return found, asks
        given["pageToken"] = page.following


def _answer(content: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> ForwardResponse:
    return ForwardResponse.model_construct(status=status, headers=[], body=json.dumps(content).encode())
