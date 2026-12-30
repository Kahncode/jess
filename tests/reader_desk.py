"""Jess with the files you add, the script library and the sandbox, and invented files of kinds it has no reader of its own for."""

import json
import struct
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.jobs import Work
from jess.sandbox import running as running_programs
from jess.settings import JessSettings
from tests.capture_desk import Capturing
from tests.code_desk import CodeDesk
from tests.fake_openrouter import LARGE, SMALL, Reply, calls, listed
from tests.file_samples import zipped
from tests.library_desk import LibraryDesk, library_desk
from tests.sandbox_desk import running_sandbox
from tests.source_desk import source_desk

QZX, EPUB = "reader_of_515a5831__qzx", "reader_of_epub_zip__epub"
_TYPES = '''"""Reads {what}."""

{imports}
from pathlib import Path

from pydantic import BaseModel


class Given(BaseModel):
    file: str


class Part(BaseModel):
    place: str
    text: str


class Answer(BaseModel):
    parts: list[Part]


def run(given: Given) -> Answer:
    content = Path(given.file).read_bytes()
'''
_READS_QZX = """    if not content.startswith(b"QZX1"):
        msg = "This isn't a QZX file"
        raise ValueError(msg)
    parts, at = list[Part](), 4
    while at < len(content):
        (length,) = struct.unpack_from("<I", content, at)
        at += 4 + length
        parts.append(Part(place=f"Record {len(parts) + 1}", text=content[at - length : at].decode()))
    return Answer(parts=parts)
"""
_READS_EPUB = """    parts = list[Part]()
    with zipfile.ZipFile(BytesIO(content)) as book:
        for name in sorted(each for each in book.namelist() if each.endswith(".xhtml")):
            text = re.sub(r"<[^>]+>", "", book.read(name).decode())
            parts.append(Part(place=f"Chapter {len(parts) + 1}", text=text))
    return Answer(parts=parts)
"""


def qzx(*records: str) -> bytes:
    """The invented kind: four letters, then each text after its length."""
    return b"QZX1" + b"".join(struct.pack("<I", len(each.encode())) + each.encode() for each in records)


def epub(*chapters: str) -> bytes:
    pages: dict[str, str | bytes] = {f"OEBPS/{at}.xhtml": f"<p>{each}</p>" for at, each in enumerate(chapters)}
    return zipped({"mimetype": "application/epub+zip", "META-INF/container.xml": "<container/>", **pages})


def script(body: str, imports: str = "", what: str = "files of an invented kind") -> str:
    return _TYPES.format(what=what, imports=imports).replace('"""\n\n\nfrom', '"""\n\nfrom') + body


def writes(code: str, tests: str = '"""Its tests."""\n') -> Reply:
    return calls("final_result", code=code, tests=tests)


READS_QZX = script(_READS_QZX, "import struct")
QZX_TESTS = f"""import struct
from pathlib import Path

import pytest

from library.scripts.{QZX} import Given, run


def test_reads_each_record(tmp_path: Path) -> None:
    there = tmp_path / "a file"
    there.write_bytes(b"QZX1" + struct.pack("<I", 5) + b"Hello")
    assert [(each.place, each.text) for each in run(Given(file=str(there))).parts] == [("Record 1", "Hello")]


def test_refuses_another_kind(tmp_path: Path) -> None:
    there = tmp_path / "a file"
    there.write_bytes(b"other")
    with pytest.raises(ValueError, match="QZX"):
        run(Given(file=str(there)))
"""
READS_EPUB = script(_READS_EPUB, "import re\nimport zipfile\nfrom io import BytesIO", "the text of a book in EPUB")


@dataclass
class ReaderDesk:
    adding: Capturing
    library: LibraryDesk

    def will_write(self, *answers: Reply) -> None:
        """What the model for readers answers, in turn. Any other call is told there is nothing."""
        self.adding.desk.outside.answers = [*answers]

    def asked_to_write(self) -> list[str]:
        """What it was told each time, after its instructions."""
        asked = [json.loads(each.content) for each in self.adding.desk.outside.calls]
        return [
            str(each["messages"][1:])
            for each in asked
            if str(each["messages"][0]["content"]).startswith("You write a reader")
        ]

    async def runs(self, query: str) -> list[dict[str, Any]]:
        return await self.library.rows(f"SELECT * FROM runs WHERE {query} ORDER BY id")  # noqa: S608 - a test's own


@asynccontextmanager
async def reader_desk(  # noqa: PLR0913 - what stands around it
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    real_checks: bool,
) -> AsyncIterator[ReaderDesk]:
    root = settings.data.root
    assert root is not None
    async with (
        running_sandbox(tmp_path) as running,
        source_desk(settings, database, user_id, tmp_path, monkeypatch) as adding,
    ):
        with_sandbox = adding.settings.model_copy(update={"sandbox": running.settings})
        monkeypatch.setattr(running_programs, "get_settings", lambda: with_sandbox)
        room: dict[str, Any] = {"context_length": 200_000}
        adding.desk.outside.models = [
            listed(LARGE, "0.000004", "0.00002", **room),
            listed(SMALL, "0.000001", "0.000005", **room),
        ]
        code = CodeDesk(Work(database, user_id), adding.desk.secrets, running, tmp_path)
        async with library_desk(code, root, monkeypatch, real_checks=real_checks) as library:
            yield ReaderDesk(adding, library)
