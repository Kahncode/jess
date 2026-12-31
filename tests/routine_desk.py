"""Routines for a test: built-in parts registered here alone, and Jess with its models, its worker and a brain."""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, register_part
from jess.commands.runs import agents
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.db.database import Database
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from tests.chat_desk import ChatDesk, chat_desk
from tests.model_desk import reach

# Up for long: no catch-ups
UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))


class Greeting(BaseModel):
    says: str = "Good morning"


async def _greet(_: AsyncSession, settings: Greeting, __: datetime) -> Sequence[PartRow]:
    return [PartRow(text=settings.says, untrusted=False)]


async def _mail(_: AsyncSession, __: NoSettings, ___: datetime) -> Sequence[PartRow]:
    return [PartRow(text="An email about the move", untrusted=True), PartRow(text="Two to answer", untrusted=False)]


async def _break(session: AsyncSession, _: NoSettings, __: datetime) -> Sequence[PartRow]:
    # What it did to the transaction isn't the others' either
    await session.execute(text("SELECT 1 / 0"))
    return []


async def _nothing(_: AsyncSession, __: NoSettings, ___: datetime) -> Sequence[PartRow]:
    return []


GREETING = register_part(PartKind("tests.greeting", "A greeting", Greeting, _greet))
MAIL = register_part(PartKind("tests.mail", "Mail", NoSettings, _mail))
BROKEN = register_part(PartKind("tests.broken", "Broken", NoSettings, _break))
EMPTY = register_part(PartKind("tests.empty", "Empty", NoSettings, _nothing))
EVERY_DAY = {"kind": "at_time", "at": "08:00:00", "days": [0, 1, 2, 3, 4, 5, 6]}


def built_in(kind: PartKind[Any], **settings: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"part": {"type": "built_in", "kind": kind.name, "settings": settings}}


def own(name: str, words: str, page: str | None = None, new: str | None = None) -> dict[str, Any]:
    kept = None if page is None else {"page": page, "new": new}
    return {"part": {"type": "own", "name": name, "words": words, "kept_on": kept}}


def routine(*parts: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"name": "Morning", "schedule": EVERY_DAY, "parts": list(parts)} | more


@dataclass
class RoutineDesk:
    chats: ChatDesk
    settings: JessSettings

    async def add(self, *parts: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401
        return (await self.chats.write("POST", "/routines", routine(*parts, **more)))["value"]

    async def change(self, routine: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401
        """`more` in the place of what it has."""
        now = await self.chats.read(f"/routines/{routine['id']}")
        parts = [{key: each[key] for key in ("id", "is_on", "part")} for each in now["parts"]]
        body = {key: now[key] for key in ("name", "schedule", "answered")} | {"parts": parts} | more
        return await self.chats.write("PUT", f"/routines/{routine['id']}", body)

    async def run(self, routine: dict[str, Any]) -> dict[str, Any]:
        """Now, as you do from Automations, until nothing is left to do: what it shows."""
        await self.chats.write("POST", f"/automations/routines/{routine['runs_as']}/run-now")
        await self.claim(routine)
        await self.work()
        return (await self.shown(routine))[0]

    async def claim(self, routine: dict[str, Any]) -> None:
        """
        What you asked to run now, if it is on already: it runs from its wake.

        Claimed at the moment you asked: read again, the machine's clock may have stepped back to before it.
        """
        found = await self.rows("SELECT run_now_at FROM routines WHERE name = :name", name=routine["runs_as"])
        asked = found[0]["run_now_at"] if found else None
        async with self.chats.work.transaction() as session:
            await claim_due_wakes(session, asked or datetime.now(UTC), UP)

    async def undo(self, written: dict[str, Any]) -> None:
        await self.chats.write("POST", f"/activity/{written['change_set_id']}/undo")

    async def answer(self, answer: dict[str, Any], status: int = 200) -> Any:  # noqa: ANN401
        """To the only open card."""
        (card,) = await self.rows("SELECT id, version FROM decisions WHERE state = 'open'")
        said = {"version": card["version"], "answer": answer}
        return await self.chats.write("POST", f"/decisions/{card['id']}/answer", said, status)

    async def shown(self, routine: dict[str, Any]) -> list[dict[str, Any]]:
        return await self.chats.read(f"/routines/{routine['id']}/runs")

    async def open(self, run: dict[str, Any], part: int = 0) -> dict[str, Any]:
        """The chat of a part."""
        path = f"/routines/runs/{run['run_id']}/parts/{run['parts'][part]['id']}/chat"
        return await self.chats.write("POST", path)

    async def work(self) -> None:
        """Until nothing is due: a job may queue another as it ends."""
        due = "SELECT count(*) FROM procrastinate_jobs WHERE status = 'todo' AND coalesce(scheduled_at <= now(), true)"
        while (await self.rows(due))[0]["count"]:
            await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def rows(self, query: str, **values: object) -> list[dict[str, Any]]:
        async with self.chats.work.transaction() as session:
            return [dict(each) for each in (await session.execute(text(query), values)).mappings()]

    async def wake(self, routine: dict[str, Any]) -> datetime | None:
        query = "SELECT due_at FROM wakes w JOIN routines r ON r.id = w.routine_id WHERE r.name = :name"
        found = await self.rows(query, name=routine["runs_as"])
        return found[0]["due_at"] if found else None


@asynccontextmanager
async def routine_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[RoutineDesk]:
    async with chat_desk(settings, database, user_id, folder) as chats:
        reached = settings.model_copy(update={"secrets": reach(chats.models.secrets)})
        monkeypatch.setattr(agents, "get_settings", lambda: reached)
        yield RoutineDesk(chats, settings)
