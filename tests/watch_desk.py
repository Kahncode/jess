"""Watching a page or a service at a test's time: a chat that asks for it, the looks the worker runs, and what you get."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from jess.commands.runs import agents
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.commands.secrets.client import SecretsClient
from jess.commands.series import clock
from jess.jobs import Work
from jess.library.bench import Bench
from jess.library.ruling import WATCH
from jess.library.tree import SCRIPTS
from jess.sandbox import running as running_programs
from jess.sandbox.client import Ended, Program
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from shared.sandbox_frames import Reason
from tests.code_desk import CodeDesk
from tests.fake_openrouter import Reply, calls
from tests.library_desk import LibraryDesk, library_desk
from tests.sandbox_desk import Running

UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))
SAYS = "the ski pass goes on sale"
_TOLD_BY_CODE = 'came_true=found[1] == "on sale"'
_SCRIPT = '''"""Tells when the ski pass goes on sale."""

import re

from library.watching import Look, Seen


class Given(Look):
    """What it says."""


class Answer(Seen):
    """The state of the sale."""


def run(given: Given) -> Answer:
    found = re.search(r"{label}: ([^\\n]+)", given.text)
    if found is None:
        return Answer(recognised=False)
    return Answer(recognised=True, sees=found[0], {told})
'''
TESTS = '''"""Its tests."""

from library.scripts.{name} import Given, run


def test_tells_when_it_is_on_sale() -> None:
    assert run(Given(text="Ski pass: on sale")).came_true
    assert not run(Given(text="Ski pass: soon")).came_true
    assert not run(Given(text="Sign in")).recognised
'''


def script(label: str = "Ski pass", *, by_code: bool = True) -> str:
    return _SCRIPT.replace("{label}", label).replace("{told}", _TOLD_BY_CODE if by_code else "came_true=None")


def writes(code: str, *, happened: bool = False) -> Reply:
    return calls("final_result", can_tell=True, happened=happened, code=code, tests='"""Its tests."""\n')


@dataclass
class WatchDesk:
    work: Work
    settings: JessSettings
    library: LibraryDesk
    now: datetime

    async def goes_by(self, **time: float) -> None:
        """Time goes by, and the worker does what is due: the look, then what it fired."""
        self.now += timedelta(**time)
        while await self._claimed():
            await self._work()
            # A check queues its look, which runs in the next pass
            while await self.rows("SELECT 1 FROM runs WHERE status = 'running' AND trigger = 'background'"):
                await self._work()

    async def _claimed(self) -> int:
        async with self.work.transaction() as session:
            return await claim_due_wakes(session, self.now, UP)

    async def _work(self) -> None:
        await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def rows(self, query: str) -> list[dict[str, Any]]:
        async with self.work.transaction() as session:
            return [dict(each) for each in (await session.execute(text(query))).mappings()]

    async def cards(self) -> list[tuple[str, str, str]]:
        """The open ones: their kind, title and line."""
        found = await self.rows("SELECT kind, payload FROM decisions WHERE state = 'open' ORDER BY id")
        return [(each["kind"], each["payload"]["title"], each["payload"]["line"]) for each in found]

    async def looks(self) -> list[str]:
        query = "SELECT output FROM runs WHERE trigger = 'background' AND item_id IS NOT NULL ORDER BY id"
        return [each["output"] for each in await self.rows(query)]


async def _nothing() -> None:
    pass


def _runs_here(monkeypatch: pytest.MonkeyPatch) -> None:
    """A script that watches runs in the test's own process: it is pure, and each look would start another for it."""
    in_sandbox = Bench.run

    async def run(bench: Bench, program: Program) -> Ended:
        files = {path.removeprefix(".library/"): content for path, content in program.files.items()}
        if WATCH.path not in files or "given.json" not in files:
            return await in_sandbox(bench, program)
        (code,) = [each for path, each in files.items() if path.startswith(SCRIPTS) and each]
        made: dict[str, Any] = {"__name__": "watch"}
        exec(code.replace(WATCH.module.encode(), b"jess.library.watching"), made)  # noqa: S102 - the test's own script
        answer = made["run"](made["Given"].model_validate_json(files["given.json"]))
        return Ended(Reason.FINISHED, 0, b"", b"", {".library/answer.json": answer.model_dump_json().encode()})

    monkeypatch.setattr(Bench, "run", run)


@asynccontextmanager
async def watch_desk(  # noqa: PLR0913, PLR0917 - what stands around it
    settings: JessSettings,
    work: Work,
    client: SecretsClient,
    sandbox: Running,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    real_checks: bool = False,
) -> AsyncIterator[WatchDesk]:
    root = settings.data.root
    assert root is not None
    ours = settings.model_copy(update={"sandbox": sandbox.settings})
    monkeypatch.setattr(running_programs, "get_settings", lambda: ours)
    # The worker's own, which each run closes
    monkeypatch.setattr(agents, "SecretsClient", lambda _: client)
    monkeypatch.setattr(client, "close", _nothing)
    if not real_checks:
        _runs_here(monkeypatch)
    code = CodeDesk(work, client, sandbox, folder)
    async with library_desk(code, root, monkeypatch, real_checks=real_checks) as library:
        desk = WatchDesk(work, settings, library, datetime.now(UTC))
        monkeypatch.setattr(clock, "now", lambda: desk.now)
        yield desk


async def a_space(work: Work) -> UUID:
    from tests.items import space  # noqa: PLC0415 - beside what a test makes itself

    async with work.transaction() as session:
        return await space(session, f"Home {uuid4().hex[:6]}")
