"""Skills for a test: Jess with its models, its worker and its routines, and a data folder to look into."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.runs.leases import HeldRun
from jess.commands.skills.recorded import settle
from jess.commands.skills.writing import WriteSkill
from jess.data_repo import Area, DataRepo
from jess.db.database import Database
from jess.db.skill_models import SkillRow
from jess.jobs import Work
from jess.settings import JessSettings
from tests.fake_openrouter import Reply, calls
from tests.routine_desk import RoutineDesk, routine_desk

EXAMPLE = '{"given": "We chose the blue one.", "answer": {"decided": {"asks": "How many were decided", "is": 1}}}\n'
PASSES, FAILS = {"decided": 1}, {"decided": 3}


def skill(body: str = "Start with what was decided.", name: str = "minutes", **said: Any) -> str:  # noqa: ANN401
    header = {"name": name, "description": "Turning notes into minutes"} | said
    lines = "\n".join(f"{key}: {json.dumps(value)}" for key, value in header.items())
    return f"---\n{lines}\n---\n{body}\n"


def answers(given: dict[str, Any]) -> Reply:
    """What the model gives on a skill's example."""
    return calls("final_result", **given)


@dataclass
class SkillDesk:
    routines: RoutineDesk
    data: Path

    @property
    def outside(self) -> Any:  # noqa: ANN401
        return self.routines.chats.outside

    async def write(self, text: str | None, example: str | None = EXAMPLE, name: str = "minutes") -> UUID:
        """As the user asked for it. The change's id."""
        command = WriteSkill(name=name, text=text, recorded=example, why="you asked")
        async with self.routines.chats.work.transaction() as session:
            change_set_id = (await execute(session, command, actor=Actor.JESS)).change_set_id
        assert change_set_id is not None
        return change_set_id

    async def settle(self) -> dict[str, SkillRow]:
        async with self.routines.chats.work.transaction() as session:
            return (await settle(session)).rows

    async def listed(self, name: str = "minutes") -> dict[str, Any] | None:
        found = await self.routines.chats.read("/library/skills")
        return next((each for each in found if each["name"] == name), None)

    async def drafts(self) -> list[dict[str, Any]]:
        return await self.routines.chats.read("/library/drafts")

    async def use(self, draft: dict[str, Any], status: int = 200) -> Any:  # noqa: ANN401
        return await self.routines.chats.write("POST", f"/library/drafts/{draft['id']}/use", status=status)

    async def drop(self, draft: dict[str, Any]) -> None:
        await self.routines.chats.write("POST", f"/library/drafts/{draft['id']}/drop")

    def path(self, name: str = "minutes", file: str = "SKILL.md") -> Path:
        return self.data / "skills" / "prose" / name / file

    def commits(self) -> list[str]:
        """Newest first."""
        return [each.summary for each in DataRepo(self.data).history(Area.SKILL, "prose", 50)]


def noted(monkeypatch: pytest.MonkeyPatch) -> list[frozenset[str]]:
    """The commands each transaction of a run may use, from now on."""
    asked: list[frozenset[str]] = []
    work = HeldRun.work

    def note(held: HeldRun, commands: frozenset[str] = frozenset()) -> Work:
        asked.append(commands)
        return work(held, commands)

    monkeypatch.setattr(HeldRun, "work", note)
    return asked


@asynccontextmanager
async def skill_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SkillDesk]:
    assert settings.data.root is not None
    async with routine_desk(settings, database, user_id, folder, monkeypatch) as routines:
        yield SkillDesk(routines, settings.data.root)
