"""The versions of a file in the fake Google's Drive, and the comments on it."""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import httpx2

from tests.fake_google.answers import refused
from tests.fake_google.synced import Item

if TYPE_CHECKING:
    from tests.fake_google.drive_api import FakeDrive

_FILE = "/drive/v3/files/([A-Za-z0-9_-]+)"
# As short as a list's
_PAGES = {"revisions": 30, "comments": 2}
_MOST_KEPT = 200


@dataclass
class Revisions:
    all: list[Item] = field(default_factory=list)
    contents: dict[str, bytes] = field(default_factory=dict)
    made: int = 0

    def add(self, content: bytes, at: str, *, kept: bool) -> Item:
        self.made += 1
        revision = {
            "id": f"rev{self.made}",
            "modifiedTime": at,
            "keepForever": kept,
            "md5Checksum": hashlib.md5(content).hexdigest(),  # noqa: S324 - as Google names it
            "size": str(len(content)),
        }
        self.contents[revision["id"]] = content
        self.all.append(revision)
        return revision

    def drop_old(self) -> None:
        """What Google does after 30 days: only those kept for good stay, and the last."""
        self.all = [each for each in self.all[:-1] if each["keepForever"]] + self.all[-1:]


def shown(item: Item, fields: str) -> Item:
    if not fields:
        return {name: item[name] for name in ("id", "name", "mimeType") if name in item}
    while (flat := re.sub(r"\([^()]*\)", "", fields)) != fields:
        fields = flat
    names = set(fields.split(","))
    return {name: value for name, value in item.items() if name in names}


def _page(request: httpx2.Request, name: str, found: list[Item]) -> httpx2.Response:
    asked = request.url.params
    fields = re.search(rf"{name}\((.*)\)$", asked.get("fields", ""))
    if fields is None:
        return refused(400, "badRequest", "The 'fields' parameter is required for this method.")
    start = int(asked.get("pageToken", "page-0").removeprefix("page-"))
    end = start + _PAGES[name]
    more = {"nextPageToken": f"page-{end}"} if end < len(found) else {}
    return httpx2.Response(200, json={name: [shown(each, fields[1]) for each in found[start:end]]} | more)


def _revisions(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    return _page(request, "revisions", drive.revisions[file["id"]].all)


def _revision(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    revisions, wanted = drive.revisions[file["id"]], request.url.path.rpartition("/")[2]
    found = next((each for each in revisions.all if each["id"] == wanted), None)
    if found is None:
        return refused(404, "notFound", "Revision not found")
    if request.method == "PATCH":
        if sum(each["keepForever"] for each in revisions.all) >= _MOST_KEPT:
            return refused(403, "revisionsKeepForeverLimitExceeded", "Too many revisions are kept forever.")
        found |= json.loads(request.content)
    elif request.url.params.get("alt") == "media":
        return httpx2.Response(200, content=revisions.contents[wanted])
    return httpx2.Response(200, json=shown(found, request.url.params.get("fields", "id")))


def _comments(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    return _page(request, "comments", drive.comments.get(file["id"], []))


def _comment(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    wanted = request.url.path.split("/")[6]
    found = next((each for each in drive.comments.get(file["id"], []) if each["id"] == wanted), None)
    fields = request.url.params.get("fields")
    if found is None:
        return refused(404, "notFound", "Comment not found")
    if fields is None:
        return refused(400, "badRequest", "The 'fields' parameter is required for this method.")
    if request.method == "GET":
        return httpx2.Response(200, json=shown(found, fields))
    at = f"2027-01-02T10:00:{len(found['replies']):02d}.000Z"
    reply = json.loads(request.content) | {"id": f"reply-{len(found['replies']) + 1}", "createdTime": at}
    found["replies"].append(reply | {"author": {"displayName": "You", "me": True}, "deleted": False})
    found["modifiedTime"] = at
    return httpx2.Response(200, json=shown(reply, fields))


type _Answer = Callable[[httpx2.Request, FakeDrive, Item, set[str]], httpx2.Response]
HISTORY_ROUTES: tuple[tuple[str, str, _Answer], ...] = (
    ("GET", f"{_FILE}/revisions", _revisions),
    ("GET", f"{_FILE}/revisions/[^/]+", _revision),
    ("PATCH", f"{_FILE}/revisions/[^/]+", _revision),
    ("GET", f"{_FILE}/comments", _comments),
    ("GET", f"{_FILE}/comments/[^/]+", _comment),
    ("POST", f"{_FILE}/comments/[^/]+/replies", _comment),
)
