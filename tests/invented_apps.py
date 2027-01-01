"""Two apps that don't exist, a list of tasks and one of notes, each behind an MCP server: Jess has no code for either."""

import base64
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, override

from httpx2 import Request

from tests.fake_mcp import FakeMcp

# Of an attachment
PICTURE = b"\x89PNG\r\n\x1a\n" + bytes(range(20))


def tool(
    name: str, /, *, acts: bool = False, required: tuple[str, ...] = (), **takes: str | list[str]
) -> dict[str, Any]:
    schema = {"type": "object", "properties": {each: {"type": kind} for each, kind in takes.items()}}
    return {
        "name": name,
        "title": name.replace("_", " ").capitalize(),
        "description": f"{name.replace('_', ' ').capitalize()} of this app.",
        "inputSchema": schema | {"required": list(required)},
        "annotations": {"readOnlyHint": not acts} | ({"destructiveHint": False} if acts else {}),
    }


@dataclass
class InventedApp(FakeMcp):
    lets: str = "anyone"
    # Called with each call before it is answered: it may raise, or change what is there
    before: Callable[[str, dict[str, Any]], None] = lambda _name, _given: None
    # What it answers instead of the next calls: a refusal in its own words
    refusals: list[str] = field(default_factory=list)
    # The call it does, by its number in `calls`, and then answers with an error of its own
    breaks_at: int | None = None

    @override
    def _result(self, message: dict[str, Any], request: Request) -> dict[str, Any]:
        if message["method"] != "tools/call" or message["params"]["name"] not in self.tools:
            return super()._result(message, request)
        name, given = message["params"]["name"], message["params"].get("arguments", {})
        self.before(name, given)
        self.calls.append((name, given))
        if self.refusals:
            return _said(self.refusals.pop(0), failed=True)
        try:
            answer = self.answer(name, given)
        except KeyError:
            return _said("There is no such thing", failed=True)
        broken = {"error": {"code": -32603, "message": "Internal error"}}
        return broken if len(self.calls) == self.breaks_at else answer

    def answer(self, name: str, given: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def read(self) -> list[str]:
        """The tools that were used, each once."""
        return sorted({name for name, _ in self.calls})


def _said(content: Any, *, failed: bool = False) -> dict[str, Any]:  # noqa: ANN401 - any JSON
    text = content if isinstance(content, str) else json.dumps(content)
    return {"result": {"content": [{"type": "text", "text": text}], "isError": failed}}


@dataclass
class TaskApp(InventedApp):
    """Lists by a cursor, whole, and says how many there are. It has two actions."""

    tasks: dict[int, dict[str, Any]] = field(default_factory=dict)
    archived: list[int] = field(default_factory=list)
    page: int = 100

    def __post_init__(self) -> None:
        listed = [
            tool("list_tasks", cursor="string"),
            tool("archive_task", acts=True, required=("task_id",), task_id=["integer", "null"]),
            tool("add_task", acts=True, required=("name",), name="string"),
        ]
        self.tools = {each["name"]: each for each in listed}

    def fill(self, count: int) -> None:
        self.tasks = {
            1000 + at: {"id": 1000 + at, "name": f"Task number {at}", "when": "2027-03-04", "note": None}
            for at in range(count)
        }

    @override
    def answer(self, name: str, given: dict[str, Any]) -> dict[str, Any]:
        if name == "archive_task":
            self.archived.append(self.tasks.pop(given["task_id"])["id"])
            return _said({"ok": True})
        assert name == "list_tasks", name
        there, start = list(self.tasks.values()), int(given.get("cursor") or 0)
        after = start + self.page
        cursor = str(after) if after < len(there) else None
        return _said({"tasks": there[start:after], "next_cursor": cursor, "total": len(there)})


@dataclass
class NoteApp(InventedApp):
    """Lists names alone, by numbered pages. Notes are read fifty at a time, and may have a picture. It says no count."""

    notes: dict[str, str] = field(default_factory=dict)
    pictures: dict[str, bytes] = field(default_factory=dict)
    locked: set[str] = field(default_factory=set)
    page: int = 50

    def __post_init__(self) -> None:
        listed = [
            tool("list_notes", page="integer"),
            tool("get_notes", required=("note_ids",), note_ids="array"),
            tool("get_picture", required=("note_id",), note_id="string"),
            tool("remove_note", acts=True, required=("note_id",), note_id="string"),
        ]
        self.tools = {each["name"]: each for each in listed}

    def fill(self, count: int) -> None:
        self.notes = {f"n-{at}": f"Thoughts of day {at}, in some words." for at in range(count)}

    @override
    def answer(self, name: str, given: dict[str, Any]) -> dict[str, Any]:
        if name == "list_notes":
            start = (int(given.get("page") or 1) - 1) * self.page
            names = [{"note_id": each, "title": f"Day/{each}"} for each in list(self.notes)[start : start + self.page]]
            return _said(names)
        if name == "get_picture":
            data = base64.b64encode(self.pictures[given["note_id"]]).decode()
            return {"result": {"content": [{"type": "image", "data": data, "mimeType": "image/png"}], "isError": False}}
        if name == "remove_note":
            return _said({"removed": self.notes.pop(given["note_id"])})
        assert (name, len(given["note_ids"]) <= 50) == ("get_notes", True), name
        return _said([self._note(each) for each in given["note_ids"]])

    def _note(self, note_id: str) -> dict[str, Any]:
        if note_id in self.locked:
            return {"note_id": note_id, "body": None, "picture": False}
        return {"note_id": note_id, "body": self.notes[note_id], "picture": note_id in self.pictures}


READS_TASKS = '''"""Reads the tasks of an app, whole, for an import."""

import json

from pydantic import BaseModel

from library.jess import PieceGiven, import_app_keep, import_app_read, import_app_where
from library.needs import Needs

NEEDS = Needs(tools=("import_app_keep", "import_app_read", "import_app_where"))


class Given(BaseModel):
    pass


class Answer(BaseModel):
    pass


def run(_: Given) -> Answer:
    cursor = import_app_where().place or ""
    while cursor != "end":
        answer = import_app_read(tool="list_tasks", arguments={"cursor": cursor})
        if answer.failed:
            msg = "The list could not be read"
            raise RuntimeError(msg)
        page = json.loads(answer.text)
        tasks = page["tasks"]
        pieces: list[PieceGiven] = [{"kind": "tasks", "id": str(each["id"]), "fields": each} for each in tasks]
        cursor = page["next_cursor"] or "end"
        import_app_keep(pieces=pieces, counts={"tasks": page["total"]}, place=cursor)
    return Answer()
'''
TASKS_TEST = '''"""Its tests."""

import json
from types import SimpleNamespace
from typing import Any

import pytest

from library.scripts import {name} as script


def test_reads_each_page_from_where_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    kept: list[dict[str, Any]] = []
    asked: list[str] = []

    def read(tool: str, arguments: dict[str, str]) -> SimpleNamespace:
        asked.append(f"{{tool}} {{arguments['cursor']}}")
        page = {{"tasks": [{{"id": 7, "name": "Paint"}}], "next_cursor": None, "total": 3}}
        return SimpleNamespace(text=json.dumps(page), failed=False)

    monkeypatch.setattr(script, "import_app_where", lambda: SimpleNamespace(place="2"))
    monkeypatch.setattr(script, "import_app_read", read)
    monkeypatch.setattr(script, "import_app_keep", lambda **given: kept.append(given))
    script.run(script.Given())
    assert asked == ["list_tasks 2"]
    assert [each["place"] for each in kept] == ["end"]
'''
READS_NOTES = '''"""Reads the notes of an app, with their pictures, for an import."""

import json

from pydantic import BaseModel

from library.jess import import_app_keep, import_app_read, import_app_save, import_app_where
from library.needs import Needs

NEEDS = Needs(tools=("import_app_keep", "import_app_read", "import_app_save", "import_app_where"))
_AT_ONCE = 50


class Given(BaseModel):
    pass


class Answer(BaseModel):
    pass


def run(_: Given) -> Answer:
    number = int(import_app_where().place or 1)
    while listed := json.loads(import_app_read(tool="list_notes", arguments={"page": number}).text):
        titles = {each["note_id"]: each["title"] for each in listed}
        there = set(import_app_where(kind="notes", ids=list(titles)).there)
        left = [each for each in titles if each not in there]
        for start in range(0, len(left), _AT_ONCE):
            _read(left[start : start + _AT_ONCE], titles)
        number += 1
        import_app_keep(place=str(number))
    return Answer()


def _read(note_ids: list[str], titles: dict[str, str]) -> None:
    pieces, unread = [], []
    for note in json.loads(import_app_read(tool="get_notes", arguments={"note_ids": note_ids}).text):
        note_id = note["note_id"]
        if note["body"] is None:
            unread.append({"kind": "notes", "id": note_id, "why": "refused"})
            continue
        if note["picture"]:
            where = {"tool": "get_picture", "arguments": {"note_id": note_id}}
            import_app_save(kind="pictures", id=note_id, path=f"{titles[note_id]}.png", **where)
        pieces.append({"kind": "notes", "id": note_id, "path": f"{titles[note_id]}.md", "text": note["body"]})
    import_app_keep(pieces=pieces, unread=unread)
'''
