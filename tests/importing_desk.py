"""An import gone through: a model that groups what it is told of and reads each part, and your answers."""

import json
import re
import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, overload, override
from uuid import UUID

import httpx2
import pytest

from jess.commands.importing import group_run, part_run
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.imports import imports_pass
from tests.conftest import write_headers
from tests.fake_openrouter import Reply, calls
from tests.import_desk import Importing, import_desk, zipped

GROUPS, READS = "What they brought from", "# The whole import"
_NAMED = re.compile(r"^\s*([DFT]\d+): (.+?)(?:, (?:a|the|which) .*)?$", re.MULTILINE)
MARKS = re.compile(r"<<(?:end )?outside \w+>>")
_NUMBER = re.compile(r"^Number (\d+)\. (.+):$", re.MULTILINE)


class Always(Sequence[Callable[[str], Reply]]):
    """The same function answers every call."""

    def __init__(self, answer: Callable[[str], Reply]) -> None:
        self.answer = answer

    @overload
    def __getitem__(self, at: int) -> Callable[[str], Reply]: ...
    @overload
    def __getitem__(self, at: slice) -> Always: ...
    @override
    def __getitem__(self, at: int | slice) -> Callable[[str], Reply] | Always:
        return self if isinstance(at, slice) else self.answer

    @override
    def __len__(self) -> int:
        return 1


def named(told: str) -> dict[str, str]:
    """The short name of each folder, file and table of the list, by its path."""
    return {path: ref for ref, path in _NAMED.findall(MARKS.sub("", told))}


def numbered(told: str) -> list[tuple[int, str]]:
    """The number of each text a run was given, and where it is in the dump."""
    return [(int(number), path) for number, path in _NUMBER.findall(told)]


def task(of: int, title: str, **given: Any) -> dict[str, Any]:  # noqa: ANN401 - of the model's answer
    return {"of": of, "title": title, "why": "It is still to do"} | given


def note(of: int | list[int], path: str, **given: Any) -> dict[str, Any]:  # noqa: ANN401 - of the model's answer
    """A page of its own, or of several notes, named as the file is."""
    name = path.partition(" (")[0].rpartition("/")[2].removesuffix(".md")
    numbers = of if isinstance(of, list) else [of]
    return {"of": numbers, "page": "note", "name": name, "why": "It is worth keeping"} | given


@dataclass
class GoingThrough:
    """`parts`: the kind of each group, by its paths; `left_out`: the paths of no use. `read`: what is made of each file."""

    importing: Importing
    parts: dict[tuple[str, ...], str] = field(default_factory=dict)
    left_out: tuple[str, ...] = ()
    tables: dict[str, dict[str, Any]] = field(default_factory=dict)
    read: Callable[[int, str], dict[str, Any] | list[dict[str, Any]]] = lambda number, path: task(number, f"Do {path}")
    questions: list[dict[str, Any]] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    # Asked first of any other call: tests/importing_work_desk.py
    other: Callable[[str], Reply | None] = lambda _: None
    # What becomes of the notes of a call, by their numbers and paths. By itself, each a page of its own, as it is
    notes: Callable[[list[tuple[int, str]]], dict[str, Any]] = lambda there: {"pages": [note(*each) for each in there]}
    # What each run was told
    grouped: list[str] = field(default_factory=list)
    told: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.models.answers = Always(self._answer)

    @property
    def models(self) -> Any:  # noqa: ANN401 - the fake
        return self.importing.desk.desk.outside

    def _answer(self, told: str) -> Reply:
        if (other := self.other(told)) is not None:
            return other
        if GROUPS in told:
            self.grouped.append(told)
            refs = named(told)
            parts = [
                {"kind": kind, "title": f"The {kind}", "of": [refs.get(each, each) for each in paths]}
                for paths, kind in self.parts.items()
            ]
            out = [{"of": [refs[each] for each in self.left_out], "reason": "Nobody needs it"}] if self.left_out else []
            tables = [{"of": [refs[path]], "columns": each} for path, each in self.tables.items()]
            return calls("final_result", page="It is a list of a life", parts=parts, left_out=out, tables=tables)
        assert READS in told
        self.told.append(told)
        there = numbered(told)
        if "more characters on their page" in told:
            lines = [
                {"of": number, "page": "judging", "line": each, "why": "You said so"}
                for number, _ in there
                for each in self.rules
            ]
            return calls("final_result", rules=lines)
        if "The core facts have room" in told:
            return calls("final_result", **self.notes(there))
        made = [self.read(*each) for each in there]
        tasks = [each for some in made for each in (some if isinstance(some, list) else [some])]
        return calls("final_result", tasks=tasks, questions=self.questions)

    async def go(self, import_id: str, do: str = "start") -> httpx2.Response:
        done = await self.write("POST", f"/api/imports/{import_id}/going", {"do": do})
        await self.work()
        return done

    async def work(self) -> None:
        await self.importing.desk.work()

    async def start(self, files: dict[str, bytes], source: str = "Old notes") -> str:
        """Added as one archive, and gone through as far as it goes."""
        import_id = await self.importing.add({"dump.zip": zipped(files)}, source)
        started = await self.go(import_id)
        assert started.status_code == 200, started.text
        return import_id

    async def look_after(self) -> None:
        """The worker's loop, then its jobs."""
        now = (await self.importing.desk.run("SELECT now()")).scalar_one()
        await imports_pass(self.importing.desk.desk.database, now)
        await self.work()

    async def write(self, method: str, path: str, body: dict[str, Any]) -> httpx2.Response:
        headers = write_headers(str(uuid.uuid7()))
        return await self.importing.desk.api.request(method, path, json=body, headers=headers)

    async def get(self, path: str) -> Any:  # noqa: ANN401 - the answer's JSON
        got = await self.importing.desk.api.get(path)
        assert got.status_code == 200, got.text
        return got.json()

    async def cards(self, kind: str = "imports.part") -> list[dict[str, Any]]:
        query = (
            "SELECT id, version, payload, matter_key FROM decisions WHERE kind = :kind AND state = 'open' ORDER BY id"
        )
        rows = await self.importing.desk.run(query, kind=kind)
        return [dict(each._mapping) for each in rows]  # noqa: SLF001 - its public name

    async def part(self, card: dict[str, Any]) -> dict[str, Any]:
        return await self.get(f"/api/imports/parts/{card['matter_key'].partition(':')[2]}")

    async def answer(self, card: dict[str, Any], *, yes: bool = True) -> str:
        """The change set of it, for an undo."""
        body = {"version": card["version"], "answer": {"template": "confirm", "confirmed": yes}}
        done = await self.write("POST", f"/api/decisions/{card['id']}/answer", body)
        assert done.status_code == 200, done.text
        await self.work()
        return done.json()["change_set_id"]

    async def titles(self) -> list[str]:
        return list((await self.importing.desk.run("SELECT title FROM items ORDER BY id")).scalars())

    async def decided(self, import_id: str) -> dict[str | None, int]:
        query = "SELECT decision, count(*) AS pieces FROM import_pieces WHERE import_id = :id GROUP BY decision"
        return {each.decision: each.pieces for each in await self.importing.desk.run(query, id=import_id)}


@asynccontextmanager
async def going_through(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoingThrough]:
    async with import_desk(settings, database, user_id, tmp_path, monkeypatch) as importing:
        for each in (group_run, part_run):
            monkeypatch.setattr(each, "get_settings", lambda: importing.desk.settings)
        yield GoingThrough(importing)


def rows(count: int) -> bytes:
    listed = [{"id": str(number), "name": f"Task number {number}", "when": "2027-03-04"} for number in range(count)]
    return json.dumps(listed).encode()
