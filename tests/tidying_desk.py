"""The brain's weekly tidying: pages Jess wrote, the routine's script, then its runs, with the model a test plays."""

import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import AsyncClient

from jess.commands import Actor, execute
from jess.commands.brain.facts import RememberFact
from jess.commands.brain.known import Confidence
from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import PageKind
from jess.commands.layer import Command
from jess.commands.runs.registry import Outcome
from jess.commands.tidying import tidying_run
from jess.commands.tidying.routine import the_routine
from jess.db.database import Database
from jess.settings import JessSettings
from tests.brain_desk import files, ok
from tests.capture_desk import Capturing, capture_desk
from tests.conftest import write_headers
from tests.fake_openrouter import Reply, calls

MARTA, MARTA_LIND = "people/Marta.md", "people/Marta Lind.md"


def tidied(**found: list[dict[str, int]]) -> Reply:
    answer: dict[str, Any] = {"same": [], "links": [], "disagree": []} | found
    return calls("final_result", **answer)


def same(told: str) -> Reply:
    """Pages 1 and 2 are one."""
    assert "Page 2, " in told
    return tidied(same=[{"page": 1, "other": 2}])


def disagree(one: str, other: str, **found: list[dict[str, int]]) -> Callable[[str], Reply]:
    """The two facts with these words, by the numbers the model was given."""

    def answer(told: str) -> Reply:
        numbers = [
            int(re.findall(rf"\[F(\d+)\] (?:<<outside \w+>>)?{re.escape(each)}", told)[0]) for each in (one, other)
        ]
        return tidied(disagree=[{"fact": numbers[0], "other": numbers[1]}], **found)

    return answer


@dataclass
class Tidying:
    jess: Capturing
    data: Path

    @property
    def api(self) -> AsyncClient:
        return self.jess.api

    @property
    def files(self) -> dict[str, str]:
        return {path: content.decode() for path, content in files(self.data).items()}

    async def do(self, *commands: Command[Any], actor: Actor = Actor.JESS) -> None:
        async with self.jess.desk.database.transaction(user_id=self.jess.desk.user) as session:
            for command in commands:
                await execute(session, command, actor=actor)

    async def page(self, kind: PageKind, name: str, *facts: str, text: str = "") -> None:
        """One Jess wrote. A fact with `claimed:` before it is someone's claim, with `said:` your words."""
        folder = {PageKind.PERSON: "people", PageKind.COMPANY: "companies", PageKind.NOTE: "notes"}[kind]
        await self.do(CreatePage(kind=kind, name=name, text=text))
        for fact in facts:
            how, _, words = fact.rpartition(":")
            confidence = {"claimed": Confidence.CLAIMED, "said": Confidence.STATED}.get(how, Confidence.INFERRED)
            source = "an email" if how == "claimed" else None
            await self.do(RememberFact(path=f"{folder}/{name}.md", text=words, confidence=confidence, source=source))

    async def sunday(self, *answers: Reply | int | Callable[[str], Reply]) -> Outcome:
        """The routine's script, then its runs. `answers`: the model's, one for each call, all of them taken."""
        models = self.jess.desk.outside
        models.answers, asked = list(answers), len(models.calls)
        async with self.jess.desk.database.transaction(user_id=self.jess.desk.user) as session:
            outcome = await (await the_routine(session)).script(session)
        await self.jess.work()
        assert models.answers == []
        assert len(models.calls) - asked == len(answers)
        return outcome

    async def read(self, path: str) -> dict[str, Any]:
        return ok(await self.api.get("/api/brain/page", params={"path": path}))

    async def write(self, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
        return ok(await self.api.request(method, f"/api{route}", json=body, headers=write_headers(str(uuid7()))))

    async def undo(self) -> None:
        """What the last run did, by one Undo."""
        query = "SELECT s.id FROM change_sets s JOIN runs r ON r.change_set_id = s.id ORDER BY r.id DESC LIMIT 1"
        change_set_id = (await self.jess.run(query)).scalar_one()
        await self.write("POST", f"/activity/{change_set_id}/undo")


@asynccontextmanager
async def tidying_desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Tidying]:
    """`settings`: with a data folder, which `database` has too."""
    data = settings.data.root
    assert data is not None
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as jess:
        monkeypatch.setattr(tidying_run, "get_settings", lambda: jess.settings)
        yield Tidying(jess, data)
