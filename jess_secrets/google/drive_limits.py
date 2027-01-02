"""
What of Drive `secrets` lets through (tech §5.1, D184): Google's permission is for all of it, so the limit is here.

`jess` passes your choice on, and names a file. Where the file is, `secrets` reads by itself at each request: its folder,
and the folder of that one, up to one you picked. A file Jess made carries a mark that only `secrets` writes. A note of
a meeting is one that an event of a calendar you own has attached. Anything else isn't there, as far as `jess` is told.
When Google doesn't say where a file is, the request ends with what Google said: a file isn't outside for that.
"""

import sqlite3
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote
from uuid import UUID

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from jess_secrets.errors import NoAnswerError
from jess_secrets.google.allowlist import CALENDAR_HOST
from jess_secrets.google.jess_calendar import Entry
from jess_secrets.store import transaction
from shared.calendar_contract import MAIN
from shared.drive_contract import DriveChoice, DriveSees, KeepDrive
from shared.drive_project_contract import document_version
from shared.forward_contract import ForwardResponse

FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"
# Private to your app at Google: nobody else can write it, nor see it. `jess` can't name it either
MARK = "jess"
FIELDS = (
    "id,name,mimeType,parents,trashed,shared,driveId,ownedByMe,modifiedTime,version,size,webViewLink,appProperties,"
    "shortcutDetails(targetId),headRevisionId,md5Checksum"
)
FILES = f"https://{CALENDAR_HOST}/drive/v3/files"
_CALENDARS = f"https://{CALENDAR_HOST}/calendar/v3"
# Folders read for one request. Past it, a file counts as outside
_MOST_LOOKS = 200
_SCHEMA = """CREATE TABLE IF NOT EXISTS drive_choices (
    connection TEXT NOT NULL, user_id TEXT NOT NULL, content TEXT NOT NULL, PRIMARY KEY (connection, user_id)
)"""
_PROJECTS = """CREATE TABLE IF NOT EXISTS drive_projects (
    connection TEXT NOT NULL, user_id TEXT NOT NULL, content TEXT NOT NULL, PRIMARY KEY (connection, user_id)
)"""
_FOLDERS = TypeAdapter(tuple[str, ...])

type Ask = Callable[[str], Awaitable[ForwardResponse]]


class LookupFailedError(Exception):
    """Google didn't say where something is: `answer` is what it said, and nothing can be told from it."""

    def __init__(self, answer: ForwardResponse) -> None:
        super().__init__(f"Google answered {answer.status}")
        self.answer = answer


class _Shortcut(BaseModel):
    target: str = Field(alias="targetId")


class File(BaseModel):
    """A file or folder, as Google gives it."""

    id: str
    kind: str = Field(default="", alias="mimeType")
    parents: list[str] = []
    trashed: bool = False
    shared: bool = False
    # Of a drive several people share: Google doesn't fill `shared` in there
    drive: str | None = Field(default=None, alias="driveId")
    version: str = ""
    # The version of what is in it. Google's own documents have none
    head: str = Field(default="", alias="headRevisionId")
    modified: str = Field(default="", alias="modifiedTime")
    marks: dict[str, str] = Field(default={}, alias="appProperties")
    shortcut: _Shortcut | None = Field(default=None, alias="shortcutDetails")

    @property
    def is_folder(self) -> bool:
        return self.kind == FOLDER

    @property
    def content_version(self) -> str:
        return self.head or document_version(self.modified)

    @property
    def others_see(self) -> bool:
        return self.shared or self.drive is not None


class _Attached(BaseModel):
    id: str = Field(default="", alias="fileId")


class _Event(BaseModel):
    status: str = ""
    attachments: list[_Attached] = []


@dataclass(frozen=True)
class EventNamed:
    """The event `jess` says a file is attached to."""

    calendar: str
    event: str


class DriveChoices:
    """Your choice for each account, in the vault's file. None kept: only the files Jess makes."""

    def __init__(self, vault: Path) -> None:
        self._path = vault

    def keep(self, asked: KeepDrive) -> None:
        with transaction(self._path) as db:
            _ready(db).execute(
                "INSERT OR REPLACE INTO drive_choices VALUES (?, ?, ?)",
                (asked.connection, str(asked.user), asked.choice.model_dump_json()),
            )
            folders = _FOLDERS.dump_json(asked.projects).decode()
            db.execute(
                "INSERT OR REPLACE INTO drive_projects VALUES (?, ?, ?)",
                (asked.connection, str(asked.user), folders),
            )

    def forget(self, user: UUID, connection: str) -> None:
        with transaction(self._path) as db:
            query = "DELETE FROM drive_choices WHERE connection = ? AND user_id = ?"
            _ready(db).execute(query, (connection, str(user)))
            db.execute("DELETE FROM drive_projects WHERE connection = ? AND user_id = ?", (connection, str(user)))

    def of(self, user: UUID, connection: str) -> DriveChoice:
        with transaction(self._path) as db:
            query = "SELECT content FROM drive_choices WHERE connection = ? AND user_id = ?"
            found = _ready(db).execute(query, (connection, str(user))).fetchone()
        return DriveChoice.model_validate_json(found[0]) if found else DriveChoice()

    def projects(self, user: UUID, connection: str) -> tuple[str, ...]:
        """The folders of yours that projects keep their files in."""
        with transaction(self._path) as db:
            query = "SELECT content FROM drive_projects WHERE connection = ? AND user_id = ?"
            found = _ready(db).execute(query, (connection, str(user))).fetchone()
        return _FOLDERS.validate_json(found[0]) if found else ()


class Choices(Protocol):
    def of(self, user: UUID, connection: str) -> DriveChoice: ...

    def projects(self, user: UUID, connection: str) -> tuple[str, ...]: ...


def _ready(db: sqlite3.Connection) -> sqlite3.Connection:
    db.execute(_SCHEMA)
    db.execute(_PROJECTS)
    return db


class Limits:
    """For one request: what it may reach, each folder on the way read once."""

    def __init__(self, choice: DriveChoice, user: UUID, ask: Ask, projects: tuple[str, ...] = ()) -> None:
        self.choice = choice
        self._projects = frozenset(projects)
        self._user = user
        self.ask = ask
        self._read: dict[str, File | None] = {}

    async def find(self, file_id: str) -> File | None:
        """None: Google has none, or too many were read. Raises `LookupFailedError`."""
        if file_id not in self._read:
            if len(self._read) >= _MOST_LOOKS:
                return None
            answer = await self.ask(address_of_file(file_id))
            self._read[file_id] = file_in(answer)
        return self._read[file_id]

    def know(self, folder: File) -> None:
        """One that a list gave: it isn't read again."""
        self._read.setdefault(folder.id, folder)

    async def lets_read(self, file: File, event: EventNamed | None = None) -> bool:
        if file.trashed:
            return False
        if self.choice.sees is DriveSees.ALL or self.is_made(file):
            return True
        if self.choice.sees is DriveSees.MADE:
            return False
        attached = event is not None and await self._is_attached(file, event)
        # What you put in a folder Jess made is for it too
        return attached or (
            (await self._is_picked(file) or await self._is_in_made(file)) and await self._leads_inside(file)
        )

    async def _leads_inside(self, file: File) -> bool:
        """A shortcut has its file's name: one to a file outside would say that it exists."""
        if file.shortcut is None:
            return True
        behind = await self.find(file.shortcut.target)
        return behind is not None and behind.shortcut is None and await self.lets_read(behind)

    async def lets_write(self, file: File) -> bool:
        """Whether it, or what is in it, may be changed. What only an event names may be read alone."""
        if file.trashed:
            return False
        return self.is_made(file) or (self.choice.write and await self.lets_read(file))

    def is_made(self, file: File) -> bool:
        return file.marks.get(MARK) == str(self._user)

    async def _is_picked(self, file: File) -> bool:
        """It is a folder you picked, or under one."""
        picked = set(self.choice.folders) if self.choice.sees is DriveSees.FOLDERS else set[str]()
        return bool(picked) and await self._is_under(file, lambda each: each.id in picked, picked)

    async def in_project(self, file: File) -> bool:
        """It is a folder a project keeps its files in, or is in one: made by Jess, or yours, which you let it write in."""
        if await self._is_in_made(file):
            return True
        if not self._projects or not self.choice.write or not await self.lets_read(file):
            return False
        return await self._is_under(file, lambda each: each.id in self._projects, self._projects)

    async def _is_in_made(self, file: File) -> bool:
        return await self._is_under(file, lambda each: each.is_folder and self.is_made(each))

    async def _is_under(self, file: File, is_it: Callable[[File], bool], known: Collection[str] = frozenset()) -> bool:
        """It is such a folder, or under one. `known`: their ids, when that says it without reading them."""
        left, seen = [file], {file.id}
        while left:
            here = left.pop()
            if is_it(here):
                return True
            for parent in here.parents:
                if parent in known:
                    return True
                if parent not in seen and (above := await self.find(parent)) is not None:
                    left.append(above)
                seen.add(parent)
        return False

    async def _is_attached(self, file: File, named: EventNamed) -> bool:
        calendar = quote(named.calendar, safe="")
        if named.calendar != MAIN:
            answer = await self.ask(f"{_CALENDARS}/users/me/calendarList/{calendar}")
            entry = _read(Entry, answer)
            if entry is None or entry.id != named.calendar or entry.access_role != "owner":
                return False
        fields = "fields=status,attachments(fileId)"
        answer = await self.ask(f"{_CALENDARS}/calendars/{calendar}/events/{quote(named.event, safe='')}?{fields}")
        event = _read(_Event, answer)
        return event is not None and event.status != "cancelled" and file.id in {each.id for each in event.attachments}


def address_of_file(file_id: str) -> str:
    return f"{FILES}/{file_id}?fields={FIELDS}&supportsAllDrives=true"


def file_in(answer: ForwardResponse) -> File | None:
    """None: there is none. Raises as `_read` does."""
    return _read(File, answer)


def body_of(answer: ForwardResponse) -> bytes | None:
    """What Google answered, None when it refused. With none of the fields asked for to give, it says 204, without a body."""
    if answer.status == HTTPStatus.NO_CONTENT:
        return b"{}"
    return answer.body if answer.status == HTTPStatus.OK else None


def _read[T: BaseModel](content: type[T], answer: ForwardResponse) -> T | None:
    """None only for what Google says isn't there. Raises `LookupFailedError`, or `NoAnswerError` for no such content."""
    if answer.status == HTTPStatus.NOT_FOUND:
        return None
    if (given := body_of(answer)) is None:
        raise LookupFailedError(answer)
    try:
        return content.model_validate_json(given)
    except ValidationError:
        # Without its cause, which quotes names
        raise NoAnswerError from None


def shown(raw: dict[str, Any], limits: Limits, file: File) -> dict[str, Any]:
    """A file as `jess` gets it: whether Jess made it, in the place of the mark, and never where it is."""
    hidden = {"parents", "appProperties"}
    return {name: value for name, value in raw.items() if name not in hidden} | {"madeByJess": limits.is_made(file)}
