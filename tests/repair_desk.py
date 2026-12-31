"""Scripts that break and are mended, on the library's desk with a model behind: what it answers, and what it was told."""

import json
import re
from collections.abc import AsyncIterator, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.library import changing
from jess.commands.models.prices import read_prices
from jess.commands.repairs import mending
from jess.commands.runs import agents
from jess.db.database import Database
from jess.jobs import Work
from jess.library import tree
from jess.library.bench import Bench
from jess.library.checks import Checked, Described
from jess.outside.markers import unmarked
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.code_desk import code_desk
from tests.fake_openrouter import LARGE, SMALL, Reply, calls, listed
from tests.library_desk import LibraryDesk, library_desk
from tests.model_desk import ModelDesk, model_desk, reach
from tests.script_desk import script

# In a test's file: it fails with this error until the script holds these words
_UNTIL = re.compile(r"# (\w+) until: (.+)")


@dataclass
class RepairDesk:
    library: LibraryDesk
    models: ModelDesk
    settings: JessSettings

    async def work(self) -> None:
        due = "SELECT 1 FROM procrastinate_jobs WHERE status = 'todo' AND coalesce(scheduled_at <= now(), true)"
        while await self.library.rows(due):
            await run_worker(self.settings, wait=False, install_signal_handlers=False)

    def will(self, *answers: Reply) -> None:
        self.models.outside.answers = [*answers]

    def told(self, tool: str) -> list[str]:
        """What each call of a model that can only answer with this field was told, but for its instructions."""
        every = [json.loads(each.content) for each in self.models.outside.calls]
        asked = [each for each in every if tool in str(each.get("tools"))]
        return [str(unmarked([one.get("content") for one in each["messages"][1:]])) for each in asked]

    async def code(self, name: str) -> str:
        return (await self.library.library()).in_use[f"library/scripts/{name}.py"].decode()


def fix(name: str, body: str, *, until: str, error: str = "ValueError", **needs: Any) -> Reply:  # noqa: ANN401
    """The whole of its files, with one test more."""
    code, tests = script(name, body, **needs)
    test = f"\n\ndef test_what_broke() -> None:\n    # {error} until: {until}\n    assert {until!r}\n"
    return calls("final_result", files=[code, {**tests, "text": tests["text"] + test}])


async def _stand_in(
    bench: Bench,  # noqa: ARG001
    files: tree.Tree,
    changed: Collection[str],
    packages: Mapping[str, bytes],  # noqa: ARG001
    *,
    tidy: bool = False,  # noqa: ARG001
) -> Checked:
    problems = [
        f"{path}: {error}"
        for path, content in files.items()
        if tree.is_test(path)
        for error, words in _UNTIL.findall(content.decode())
        if words not in files[path.replace("_test.py", ".py")].decode()
    ]
    described = Described(takes={}, gives={})
    return Checked(files, tuple(problems), {path: described for path in changed if tree.is_script(path)})


@asynccontextmanager
async def repair_desk(  # noqa: PLR0913 - what stands around it
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    real_checks: bool = False,
) -> AsyncIterator[RepairDesk]:
    root, work = settings.data.root, Work(database, user_id)
    assert root is not None
    async with (
        model_desk(database, user_id, tmp_path) as models,
        code_desk(settings, work, models.secrets, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch, real_checks=real_checks) as library,
    ):
        if not real_checks:
            monkeypatch.setattr(changing, "check", _stand_in)
            monkeypatch.setattr(mending, "run_tests", _stand_in)
        models.outside.models = [
            {**listed(model, *prices), "context_length": 200_000, "top_provider": {"max_completion_tokens": 20_000}}
            for model, *prices in ((LARGE, "0.000004", "0.00002"), (SMALL, "0.000001", "0.000005"))
        ]
        async with work.transaction() as session:
            await read_prices(session, models.secrets)
        reached = settings.model_copy(update={"secrets": reach(models.secrets)})
        monkeypatch.setattr(agents, "get_settings", lambda: reached)
        yield RepairDesk(library, models, reached)
