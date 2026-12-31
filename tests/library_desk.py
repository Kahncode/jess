"""Runs that work on the script library: its folder, the sandbox's service behind, and the real checks or a stand-in."""

import shutil
import sys
from collections.abc import AsyncIterator, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from jess.commands.library import changing
from jess.commands.library.recorded import Library, settle
from jess.commands.runs.leases import HeldRun
from jess.data_repo import Area, DataRepo
from jess.library import checks, tree
from jess.library.bench import Bench
from jess.library.checks import Checked, Described
from jess.tools.executor import Answered, call_tool
from jess_sandbox import asked
from tests.code_desk import CodeDesk

AMOUNTS = "library/shared/amounts.py"
TOTAL, TOTAL_TEST = "library/scripts/total.py", "library/scripts/total_test.py"
SCRIPT = '''"""Adds up amounts written in any common way."""

from decimal import Decimal

from pydantic import BaseModel

from library.shared.amounts import read_amount


class Given(BaseModel):
    amounts: list[str]


class Answer(BaseModel):
    total: Decimal


def run(given: Given) -> Answer:
    return Answer(total=sum((read_amount(each) for each in given.amounts), Decimal()))
'''
TESTS = """from decimal import Decimal

from library.scripts.total import Given, run


def test_adds_up() -> None:
    assert run(Given(amounts=["1,50", "2.25"])).total == Decimal("3.75")
"""
FILES = [{"path": TOTAL, "text": SCRIPT}, {"path": TOTAL_TEST, "text": TESTS}]
# A library that holds it doesn't pass the stand-in for the checks
FAILS = "# This one fails its checks\n"


@dataclass
class LibraryDesk:
    code: CodeDesk
    data: Path
    # What the stand-in was asked to check: the paths that changed, each time
    checked: list[set[str]] = field(default_factory=list)
    # The stand-in finds fault with what changed alone, as the tests do, and not with every file, as the lint does
    as_tests: bool = False

    async def write(self, held: HeldRun, files: list[dict[str, Any]], **more: Any) -> Answered:  # noqa: ANN401
        return await call_tool(held, "scripts_write", {"files": files, "why": "add up amounts", **more})

    async def run(self, held: HeldRun, name: str = "total", **given: Any) -> Answered:  # noqa: ANN401
        return await call_tool(held, "scripts_run", {"name": name, "given": given})

    async def library(self) -> Library:
        async with self.code.work.transaction() as session:
            return await settle(session)

    async def rows(self, query: str, **values: Any) -> list[dict[str, Any]]:  # noqa: ANN401
        async with self.code.work.transaction() as session:
            return [dict(each) for each in (await session.execute(text(query), values)).mappings()]

    def path(self, path: str) -> Path:
        return self.data / "skills" / path

    def commits(self) -> list[str]:
        """The library's, newest first."""
        return [each.summary for each in DataRepo(self.data).history(Area.SCRIPT, "library", 50)]


@asynccontextmanager
async def library_desk(
    code: CodeDesk, data: Path, monkeypatch: pytest.MonkeyPatch, *, real_checks: bool = False
) -> AsyncIterator[LibraryDesk]:
    desk = LibraryDesk(code, data)
    monkeypatch.setattr(checks, "PYTHON", sys.executable)
    # Without a user namespace of its own, a run's limit counts all that this machine's user runs
    monkeypatch.setattr(asked, "MOST", replace(asked.MOST, processes=5000))
    monkeypatch.setattr(checks, "LIMITS", replace(checks.LIMITS, processes=5000))

    async def stand_in(
        bench: Bench,  # noqa: ARG001
        files: tree.Tree,
        changed: Collection[str],
        packages: Mapping[str, bytes],  # noqa: ARG001
        *,
        tidy: bool = False,  # noqa: ARG001
    ) -> Checked:
        desk.checked.append(set(changed))
        problems = tuple(
            path
            for path, content in files.items()
            if FAILS.encode() in content and (path in changed or not desk.as_tests)
        )
        described = Described(takes={"properties": {"amounts": {}, "found": {}}}, gives={"properties": {"total": {}}})
        return Checked(files, problems, {path: described for path in changed if tree.is_script(path)})

    if not real_checks:
        monkeypatch.setattr(changing, "check", stand_in)
    yield desk


async def still_runs(desk: LibraryDesk) -> None:
    async with desk.code.run() as held:
        assert (await desk.run(held, amounts=["2"])).content["answer"] == {"total": "2"}


def on_a_new_server(data: Path, bundle: Path) -> None:
    shutil.rmtree(data)
    data.mkdir()
    DataRepo(data).create()
    DataRepo(data).restore(bundle)
