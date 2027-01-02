"""Time off to come with its rules, as a test says, confirms and plans them."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.calendars.days import times_of
from jess.commands.calendars.syncing import sync_accounts
from jess.commands.proposals.time_off import KeepTimeOffRules, RuledPeriod
from jess.commands.runs import agents
from jess.commands.scheduling.windows import AddWindow
from jess.commands.series import clock
from jess.commands.spaces import RenameSpace
from jess.commands.time_off.rules import TimeOffRules
from jess.db.database import Database
from jess.db.time_off_models import TimeOff
from jess.jobs.queue import DATABASE_CONTEXT_KEY
from jess.settings import JessSettings
from jess.tools.executor import Answered, call_tool
from tests.fake_openrouter import FakeOpenRouter, Reply, calls
from tests.planning_desk import BRUSSELS, PlanningDesk, planning_desk
from tests.rules_desk import RulesDesk

# To come, by the database's clock too: a card about what is over is closed. The weekdays are those of 2026
NOW = datetime(2037, 12, 24, 11, tzinfo=BRUSSELS)
AWAY = {"eventType": "outOfOffice"}
SAID = "Nothing during the day, small things in the evening, client calls only if really urgent"
EVENING = {"starts": "19:00", "ends": "21:00", "longest_task": 30, "minutes_a_day": 90}
RULES: dict[str, Any] = {
    "blocked": [{"starts": "08:00", "ends": "19:00"}],
    "allowed": [EVENING],
    "exceptions": [{"words": "client calls", "urgent_only": True, "modes": ["call"]}],
}


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """In December 2037. The 24th is a Thursday."""
    return datetime(2037, 12, day, hour, minute, tzinfo=BRUSSELS)


@dataclass
class Off:
    plan: PlanningDesk
    models: FakeOpenRouter

    def off(self, name: str, starts_at: datetime, ends_at: datetime) -> None:
        self.plan.busy(name, starts_at, ends_at, **AWAY)

    async def sync(self) -> None:
        async with self.plan.work.transaction() as session:
            await sync_accounts(session, self.plan.client, [self.plan.desk.copy.account], NOW)

    async def periods(self) -> list[TimeOff]:
        """The earliest first."""
        return sorted(await self.plan.desk.rows(TimeOff), key=lambda each: times_of(each, BRUSSELS)[0])

    async def confirm(self, rules: dict[str, Any], *periods: TimeOff) -> None:
        """As a yes to the card does."""
        found = periods or await self.periods()
        ruled = tuple(RuledPeriod(time_off_id=each.id, was=None) for each in found)
        kept = TimeOffRules.model_validate(rules)
        await self.plan.run(KeepTimeOffRules(periods=ruled, title="Ski week", words="", rules=kept))

    async def say(self, said: str, rules: dict[str, Any], left_out: tuple[str, ...] = ()) -> Answered:
        """In a chat: the model's rules for these words."""
        self.models.answers = [calls("final_result", rules=rules, left_out=list(left_out))]
        async with RulesDesk(self.plan, None).chat(said) as held:  # type: ignore[arg-type]
            wanted = {"time_off_ids": [str(each.id) for each in await self.periods()], "words": [said]}
            return await call_tool(held, "time_off_propose_rules", wanted, lambda: NOW)

    async def card(self, kind: str = "time_off.rules") -> dict[str, Any] | None:
        found = [each for each in await self.plan.api.cards() if each["kind"] == kind]
        assert len(found) <= 1
        return found[0] if found else None

    async def answer(self, *, yes: bool) -> None:
        card = await self.card()
        assert card is not None
        body = {"version": card["version"], "answer": {"template": "approve", "approved": yes}}
        answered = await self.plan.api.write(f"/api/decisions/{card['id']}/answer", body)
        assert answered.status_code == 200, answered.text

    async def job(self, task: Any, *answers: Reply) -> int:  # noqa: ANN401 - a job
        """Those of this kind that were queued, and how many."""
        self.models.answers = list(answers)
        async with self.plan.work.transaction() as session:
            gone = text("DELETE FROM procrastinate_jobs WHERE task_name = :name RETURNING args")
            queued = (await session.execute(gone, {"name": task.name})).scalars().all()
        context: Any = SimpleNamespace(additional_context={DATABASE_CONTEXT_KEY: self.plan.work.database})
        for args in queued:
            await task.func(context, **args)
        assert self.models.answers == []
        return len(queued)

    async def during(self) -> dict[str, tuple[int, int]]:
        """The day and the hour of what is planned while Work is off."""
        periods = [times_of(each, BRUSSELS) for each in await self.periods()]
        return {
            title: (starts_at.astimezone(BRUSSELS).day, starts_at.astimezone(BRUSSELS).hour)
            for title, (starts_at, *_) in (await self.plan.blocks()).items()
            if any(first <= starts_at < last for first, last in periods)
        }


@asynccontextmanager
async def off_desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Off]:
    """Today is full, and work is done on any day until 18:00."""
    monkeypatch.setattr(clock, "now", lambda: NOW)
    models = FakeOpenRouter()
    async with planning_desk(settings, database, user_id, tmp_path, models) as plan:
        plan.now = NOW
        monkeypatch.setattr(agents, "SecretsClient", lambda _: plan.client)
        monkeypatch.setattr(plan.client, "close", _nothing)
        await plan.run(RenameSpace(space_id=plan.api.space, name="Work"))
        weekly = [{"day": day, "starts": "09:00", "ends": "18:00"} for day in range(7)]
        await plan.run(AddWindow.model_validate({"name": "Office", "work": True, "hours": {"weekly": weekly}}))
        plan.busy("Course", at(24, 9), at(25, 0))
        yield Off(plan, models)
        monkeypatch.undo()


async def _nothing() -> None:
    """The desk closes its client itself."""
