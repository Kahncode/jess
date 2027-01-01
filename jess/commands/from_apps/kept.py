"""
What was read of an app so far, on the disk (tech §4.8): in the import's folder, never in a row.

Two files that only grow: the things with all they hold, then a line for each in an index. A line of the index is written
last, so a run cut at any moment leaves at worst a thing that is read once more. Every method blocks: call it in a thread.
"""

import json
import os
import shutil
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from jess.commands.imports.folder import Dump
from jess.commands.layer import CommandError
from jess.parsing.secrets_in_text import clean_path
from jess.parsing.unpacking import DumpLimits, safe_path

_LIMITS = DumpLimits()
# A larger table would be one thing, which nobody goes through (`jess.parsing.sifting`, `kinds`)
_MOST_ROWS, _MOST_TABLE_BYTES = 50_000, 60 * 1024 * 1024
_LONGEST_PATH = 700
type Key = tuple[str, str]


class TooMuchThereError(CommandError):
    code = "too_much_there"

    def __init__(self) -> None:
        super().__init__("There is more in this app than I can import at once: ask for a part of it")


@dataclass
class Index:
    """What is there, in the order it came."""

    kept: dict[Key, None] = field(default_factory=dict)
    unread: dict[Key, str] = field(default_factory=dict)
    # How many the app says there are of each kind
    said: dict[str, int] = field(default_factory=dict)
    # Where the script was, and which version of it
    place: str | None = None
    script: str | None = None

    def came(self) -> dict[str, int]:
        count: dict[str, int] = {}
        for kind, _ in self.kept:
            count[kind] = count.get(kind, 0) + 1
        return count


@dataclass(frozen=True)
class MadeFile:
    number: int
    name: str
    size_bytes: int
    # Of a page, which is one thing: a row has its own in the table
    external_id: str | None


class Fetched:
    def __init__(self, dump: Dump) -> None:
        self._dump, self.root = dump, dump.root / "fetched"
        self._things, self._index = self.root / "things.jsonl", self.root / "index.jsonl"

    def index(self) -> Index:
        found = Index()
        for line in _lines(self._index):
            key = (line.get("kind", ""), line.get("id", ""))
            if "count" in line:
                found.said[line["kind"]] = line["count"]
            elif "script" in line:
                found.script = line["script"]
            elif "place" in line:
                found.place = line["place"]
            elif "unread" in line:
                found.unread[key] = line["unread"]
            else:
                found.kept[key] = None
        # Read after all, at another try
        found.unread = {key: why for key, why in found.unread.items() if key not in found.kept}
        return found

    def keep(self, things: Iterable[dict[str, Any]], notes: Iterable[dict[str, Any]] = ()) -> None:
        """`things`: each with its `kind` and `id`, and `fields`, or `path` with `text`. `notes`: lines of the index."""
        things = list(things)
        self._check_room(sum(len(json.dumps(each)) for each in things))
        _append(self._things, things)
        _append(self._index, [*({"kind": each["kind"], "id": each["id"]} for each in things), *notes])

    def starts(self, script: str) -> None:
        """
        A version of the script starts to read, or goes on.

        What another version kept goes: it may have called the same things otherwise.
        """
        if (before := self.index().script) != script:
            if before is not None:
                self.delete()
            _append(self._index, [{"script": script}])

    def size(self) -> int:
        """Of what is noted, which only grows: whether a run brought anything."""
        return self._index.stat().st_size if self._index.is_file() else 0

    def keep_file(self, kind: str, thing_id: str, path: str, content: bytes) -> None:
        self._check_room(len(content))
        self.root.mkdir(parents=True, exist_ok=True)
        number = 1 + max((int(each.name) for each in self.root.iterdir() if each.name.isdecimal()), default=0)
        with (self.root / str(number)).open("wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        _append(self._things, [{"kind": kind, "id": thing_id, "path": path, "file": number}])
        _append(self._index, [{"kind": kind, "id": thing_id, "file": number}])

    def _check_room(self, more: int) -> None:
        there = sum(each.stat().st_size for each in self.root.iterdir()) if self.root.is_dir() else 0
        if there + more > _LIMITS.unpacked_bytes:
            raise TooMuchThereError

    def make_dump(self) -> list[MadeFile]:
        """The files of the dump, as if you had added them: a table for each kind that has fields, a file for each page."""
        shutil.rmtree(self._dump.added, ignore_errors=True)
        self._dump.added.mkdir(parents=True)
        where = self._last_of_each()
        made, names = list[MadeFile](), set[str]()
        tables: dict[str, list[int]] = {}
        self._things.parent.mkdir(parents=True, exist_ok=True)
        self._things.touch()
        with self._things.open("rb") as things:
            for (kind, thing_id), at in where.items():
                things.seek(at)
                thing = json.loads(things.readline())
                if "fields" in thing:
                    tables.setdefault(kind, []).append(at)
                    continue
                path = _apart(f"{kind}/{_path(thing['path'])}", names)
                made.append(self._page(len(made) + 1, thing, path, thing_id))
            for kind, rows in tables.items():
                things_at = (_row_at(things, at) for at in rows)
                made.append(self._table(len(made) + 1, _apart(f"{kind}.json", names), things_at, len(rows)))
        if len(made) > _LIMITS.files:
            raise TooMuchThereError
        return made

    def _last_of_each(self) -> dict[Key, int]:
        """Where each thing is, as it was read last, in the order they first came."""
        found: dict[Key, int] = {}
        for at, line in _lines_at(self._things):
            found[line["kind"], line["id"]] = at
        return found

    def _page(self, number: int, thing: dict[str, Any], name: str, thing_id: str) -> MadeFile:
        there = self._dump.added / str(number)
        if (file := thing.get("file")) is not None:
            shutil.copyfile(self.root / str(file), there)
        else:
            there.write_bytes(str(thing["text"]).encode())
        return MadeFile(number, name, there.stat().st_size, thing_id)

    def _table(self, number: int, name: str, rows: Iterator[dict[str, Any]], count: int) -> MadeFile:
        there = self._dump.added / str(number)
        with there.open("w", encoding="utf-8") as table:
            for at, each in enumerate(rows):
                # Its id is the app's, in the column rows are told apart by, and in no other
                others = {name: value for name, value in each["fields"].items() if name.strip().casefold() != "id"}
                table.write("[" if at == 0 else ",\n")
                json.dump({"id": each["id"], **others}, table, ensure_ascii=False)
            table.write("]")
        size = there.stat().st_size
        if count > _MOST_ROWS or size > _MOST_TABLE_BYTES:
            raise TooMuchThereError
        return MadeFile(number, name, size, None)

    def delete(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


def _row_at(things: Any, at: int) -> dict[str, Any]:  # noqa: ANN401 - an open file
    things.seek(at)
    return json.loads(things.readline())


def _path(said: str) -> str:
    """As the script names it, inside the folder of its kind. An app may let anyone call a page `../../key`."""
    plain = "".join(each if each.isprintable() else " " for each in said)
    parts = [each.strip() for each in plain.replace("\\", "/").split("/") if each.strip(" .")]
    path = PurePosixPath(clean_path(safe_path("/".join(parts)) if parts else "page"))
    if len(str(path)) > _LONGEST_PATH:
        path = PurePosixPath(str(path)[:_LONGEST_PATH].rstrip("/ ."))
    return str(path)


def _apart(path: str, names: set[str]) -> str:
    """Two pages of one name are told apart."""
    there, number = PurePosixPath(path), 1
    while path.casefold() in names:
        number += 1
        path = str(there.with_name(f"{there.stem} ({number}){there.suffix}"))
    names.add(path.casefold())
    return path


def _append(path: Path, lines: Iterable[dict[str, Any]]) -> None:
    if not (written := "".join(f"{json.dumps(each)}\n" for each in lines)):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab+") as file:
        _end_whole(file)
        file.write(written.encode())
        file.flush()
        os.fsync(file.fileno())


def _end_whole(file: Any) -> None:  # noqa: ANN401 - as above
    """A line cut with the process that wrote it goes: the next one starts a line of its own."""
    end = file.seek(0, os.SEEK_END)
    at = end
    while at > 0:
        start = max(0, at - 65_536)
        file.seek(start)
        if (found := file.read(at - start).rfind(b"\n")) >= 0:
            at = start + found + 1
            break
        at = start
    if at < end:
        file.truncate(at)


def _lines_at(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Each whole line and where it starts."""
    if not path.is_file():
        return
    at = 0
    with path.open("rb") as file:
        for line in file:
            if line.endswith(b"\n"):
                yield at, json.loads(line)
            at += len(line)


def _lines(path: Path) -> Iterator[dict[str, Any]]:
    return (line for _, line in _lines_at(path))
