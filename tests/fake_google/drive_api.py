"""
The Drive API of the fake Google: files found by their words, read, made, changed, moved and shared.

What was in a file before, and the comments on one, are in `drive_history`.

It limits an app to nothing but its permission, as Google does: a search gives whatever has the words, in short pages.
"""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import Message
from email.parser import BytesParser
from email.policy import HTTP
from itertools import count
from typing import Any

import httpx2

from tests.fake_google.answers import answer, refused
from tests.fake_google.drive_history import HISTORY_ROUTES, Revisions, shown
from tests.fake_google.synced import Item

DRIVE_PATHS = ("/drive/v3/", "/upload/drive/v3/")
FOLDER = "application/vnd.google-apps.folder"
_ID = "([A-Za-z0-9_-]+)"
_OWN = "application/vnd.google-apps."
_FILES, _MEET, _READ, _WRITE = "drive.file", "drive.meet.readonly", "drive.readonly", "drive"
# As short as the calendar's, so whoever reads one page only is caught
_PAGE = 2


@dataclass
class FakeDrive:
    # As Google gives them, and what is in each: of a document, its text
    files: dict[str, Item] = field(default_factory=dict)
    contents: dict[str, bytes] = field(default_factory=dict)
    # The permissions given, each with its `fileId`
    shares: list[Item] = field(default_factory=list)
    # The files and folders Google fails to answer for, by id, each with the status. A search still gives them
    failing: dict[str, int] = field(default_factory=dict)
    # What was in each file, the oldest first. Google's own documents have some too, and no `headRevisionId`
    revisions: dict[str, Revisions] = field(default_factory=dict)
    # On each file, as Google gives them
    comments: dict[str, list[Item]] = field(default_factory=dict)
    _numbers: count = field(default_factory=lambda: count(1))

    def put(
        self,
        file_id: str,
        name: str,
        *,
        kind: str = "text/plain",
        content: bytes = b"",
        parents: tuple[str, ...] = ("root",),
        **more: Any,  # noqa: ANN401 - Google's own fields
    ) -> Item:
        """Add or replace a file, or a folder of the kind `FOLDER`, with what Google fills in."""
        given = {"trashed": False, "shared": False, "ownedByMe": True}
        link = f"https://drive.google.com/file/d/{file_id}/view"
        about = {"id": file_id, "name": name, "mimeType": kind, "parents": list(parents), "webViewLink": link}
        self.files[file_id] = given | about | more
        return self.write(file_id, content)

    def write(self, file_id: str, content: bytes, *, kept: bool = False) -> Item:
        """Someone saved this in it: another revision, which Google drops in time unless it is `kept`."""
        self.contents[file_id] = content
        file = self.touch(file_id)
        revision = self.revisions.setdefault(file_id, Revisions()).add(content, file["modifiedTime"], kept=kept)
        if not file["mimeType"].startswith(_OWN):
            file |= {"headRevisionId": revision["id"], "md5Checksum": hashlib.md5(content).hexdigest()}  # noqa: S324
        return file

    def comment(self, file_id: str, words: str, *, by: str = "Sam", quoted: str = "", **more: Any) -> Item:  # noqa: ANN401
        """A comment that someone wrote on it."""
        now = f"2027-01-02T09:00:{next(self._numbers) % 60:02d}.000Z"
        item = {"id": f"comment-{next(self._numbers)}", "content": words, "createdTime": now, "modifiedTime": now}
        item |= {"author": {"displayName": by, "me": False}, "resolved": False, "deleted": False, "replies": []}
        item |= {"quotedFileContent": {"value": quoted}} if quoted else {}
        self.comments.setdefault(file_id, []).append(item | more)
        return self.comments[file_id][-1]

    def touch(self, file_id: str) -> Item:
        """It changed: another version."""
        file = self.files[file_id]
        if not file["mimeType"].startswith(_OWN):
            file["size"] = str(len(self.contents[file_id]))
        file["version"] = str(next(self._numbers))
        file["modifiedTime"] = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return file


def answer_drive(request: httpx2.Request, drive: FakeDrive, granted: set[str]) -> httpx2.Response:
    if not granted & {_FILES, _MEET, _READ, _WRITE}:
        return answer("permission_missing")
    for method, pattern, answered in _ROUTES:
        if request.method == method and (found := re.fullmatch(pattern, request.url.path)):
            if found.groups() and (status := drive.failing.get(found[1])):
                return refused(status, "backendError", "Try again later.")
            file = drive.files.get(found[1]) if found.groups() else None
            if found.groups() and (file is None or not _reaches(file, granted)):
                return refused(404, "notFound", "File not found.")
            if method != "GET" and _WRITE not in granted and not (_FILES in granted and _is_apps(file)):
                return answer("permission_missing")
            return answered(request, drive, file or {}, granted)
    return refused(404, "notFound", "Not Found")


def _is_apps(file: Item | None) -> bool:
    """The app made it. A new one is the app's."""
    return file is None or bool(file.get("appProperties"))


def _reaches(file: Item, granted: set[str]) -> bool:
    if granted & {_READ, _WRITE}:
        return True
    # `drive.meet.readonly` gives the files Google Meet made
    return (_FILES in granted and _is_apps(file)) or (_MEET in granted and file.get("byMeet") is True)


def _get(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    asked = request.url.params
    if asked.get("alt") != "media":
        return httpx2.Response(200, json=shown(file, asked.get("fields", "")))
    if file["mimeType"].startswith(_OWN):
        return refused(403, "fileNotDownloadable", "Only files with binary content can be downloaded.")
    return httpx2.Response(200, content=drive.contents[file["id"]], headers={"content-type": file["mimeType"]})


def _export(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    if not file["mimeType"].startswith(_OWN) or file["mimeType"] == FOLDER:
        return refused(403, "fileNotExportable", "Export only supports Docs Editors files.")
    kind = request.url.params["mimeType"]
    return httpx2.Response(200, content=drive.contents[file["id"]], headers={"content-type": kind})


def _list(request: httpx2.Request, drive: FakeDrive, _file: Item, granted: set[str]) -> httpx2.Response:
    asked = request.url.params
    query = asked.get("q", "")
    has = re.search(r"fullText contains '((?:[^'\\]|\\.)*)'", query)
    named = re.search(r"name = '((?:[^'\\]|\\.)*)'", query)
    marked = re.search(r"appProperties has \{ key='([^']+)' and value='([^']+)' \}", query)
    folders = set(re.findall(r"'([^']+)' in parents", query))
    words = re.sub(r"\\(.)", r"\1", has[1]).lower().split() if has else []

    def matches(file: Item) -> bool:
        text = f"{file['name']} {drive.contents[file['id']].decode(errors='ignore')}".lower()
        return (
            _reaches(file, granted)
            and not ("trashed = false" in query and file["trashed"])
            and all(word in text for word in words)
            and (not folders or not folders.isdisjoint(file["parents"]))
            and (marked is None or file.get("appProperties", {}).get(marked[1]) == marked[2])
            and (named is None or file["name"] == named[1])
        )

    found = [each for each in drive.files.values() if matches(each)]
    start = int(asked.get("pageToken", "page-0").removeprefix("page-"))
    end = start + min(_PAGE, int(asked.get("pageSize", 100)))
    fields = re.search(r"files\((.*)\)$", asked.get("fields", ""))
    body: dict[str, Any] = {"files": [shown(each, fields[1] if fields else "") for each in found[start:end]]}
    if end < len(found):
        body["nextPageToken"] = f"page-{end}"
    return httpx2.Response(200, json=body)


def _multipart(request: httpx2.Request) -> tuple[Item, bytes, str]:
    """What the file is, then what is in it, and as what it is written."""
    head = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    about, content = BytesParser(policy=HTTP).parsebytes(head + request.content).iter_parts()
    return json.loads(_bytes(about)), _bytes(content), content.get_content_type()


def _bytes(part: Message) -> bytes:
    content = part.get_payload(decode=True)
    assert isinstance(content, bytes)
    return content


def _create(request: httpx2.Request, drive: FakeDrive, _file: Item, _granted: set[str]) -> httpx2.Response:
    if request.url.path == "/drive/v3/files":
        return _create_folder(request, drive)
    if request.url.params.get("uploadType") != "multipart":
        return refused(400, "badRequest", "Bad Request")
    about, content, kind = _multipart(request)
    kept = request.url.params.get("keepRevisionForever") == "true"
    file_id = f"made-{len(drive.files) + 1}"
    more = {name: value for name, value in about.items() if name not in {"name", "mimeType", "parents"}}
    parents = tuple(about.get("parents", ("root",)))
    file = drive.put(file_id, about["name"], kind=about.get("mimeType", kind), content=content, parents=parents, **more)
    drive.revisions[file_id].all[-1]["keepForever"] = kept
    return httpx2.Response(200, json=shown(file, request.url.params.get("fields", "")))


def _create_folder(request: httpx2.Request, drive: FakeDrive) -> httpx2.Response:
    about = json.loads(request.content)
    if about.get("mimeType") != FOLDER:
        return refused(400, "badRequest", "Bad Request")
    marks = {"appProperties": about.get("appProperties", {})}
    parents = tuple(about.get("parents", ("root",)))
    folder = drive.put(f"made-{len(drive.files) + 1}", about["name"], kind=FOLDER, parents=parents, **marks)
    return httpx2.Response(200, json=shown(folder, request.url.params.get("fields", "")))


def _update(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    asked = request.url.params
    if asked.get("uploadType") == "multipart":
        about, content, _ = _multipart(request)
        drive.write(file["id"], content, kept=asked.get("keepRevisionForever") == "true")
    else:
        about = json.loads(request.content)
    file |= about
    gone = asked.get("removeParents", "").split(",")
    added = [each for each in asked.get("addParents", "").split(",") if each]
    file["parents"] = [each for each in file["parents"] if each not in gone] + added
    return httpx2.Response(200, json=shown(drive.touch(file["id"]), asked.get("fields", "")))


def _share(request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    given = json.loads(request.content)
    drive.shares.append(given | {"fileId": file["id"]})
    file["shared"] = True
    drive.touch(file["id"])
    return httpx2.Response(200, json={"id": f"share-{len(drive.shares)}", "type": given["type"], "role": given["role"]})


def _delete(_request: httpx2.Request, drive: FakeDrive, file: Item, _granted: set[str]) -> httpx2.Response:
    del drive.files[file["id"]]
    return httpx2.Response(204)


type _Answer = Callable[[httpx2.Request, FakeDrive, Item, set[str]], httpx2.Response]
_ROUTES: tuple[tuple[str, str, _Answer], ...] = (
    ("GET", "/drive/v3/files", _list),
    ("GET", f"/drive/v3/files/{_ID}", _get),
    ("GET", f"/drive/v3/files/{_ID}/export", _export),
    ("POST", "(?:/upload)?/drive/v3/files", _create),
    ("PATCH", f"(?:/upload)?/drive/v3/files/{_ID}", _update),
    ("POST", f"/drive/v3/files/{_ID}/permissions", _share),
    ("DELETE", f"/drive/v3/files/{_ID}", _delete),
    *HISTORY_ROUTES,
)
