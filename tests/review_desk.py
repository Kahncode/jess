"""A review, the weekly one unless a test says, at the times a test says, in a week it plans (`tests.planning_desk`), beside a fake Google."""

from dataclasses import dataclass
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.reviews.keeping_time import keep_time
from jess.commands.reviews.kinds import ReviewKind, words_of
from jess.commands.routines.shipped import ship, shipped_routine
from jess.commands.runs.running import run_routine
from jess.commands.runs.starting import claim_due_wakes, try_routine
from jess.commands.series import clock
from jess.jobs.queue import DATABASE_CONTEXT_KEY, USER_ARGUMENT
from tests.conftest import write_headers
from tests.planning_desk import PlanningDesk
from tests.routine_desk import UP

THIS_WEEK, NEXT_WEEK = date(2026, 12, 21), date(2026, 12, 28)


@dataclass
class ReviewDesk:
    plan: PlanningDesk
    routine: str = ""
    kind: ReviewKind = ReviewKind.WEEKLY

    @classmethod
    async def set_up(
        cls, plan: PlanningDesk, monkeypatch: pytest.MonkeyPatch, kind: ReviewKind = ReviewKind.WEEKLY
    ) -> ReviewDesk:
        """The review as Jess ships it, tried once, so on."""
        monkeypatch.setattr(clock, "now", lambda: plan.now)
        desk = cls(plan, kind=kind)
        async with plan.work.transaction() as session:
            await ship(session)
            routine = await shipped_routine(session, words_of(kind).shipped)
            assert routine is not None
            desk.routine = routine.runs_as
            run_id = await try_routine(session, desk.routine)
        await desk.carry_out(run_id)
        return desk

    async def carry_out(self, run_id: UUID) -> None:
        """The run's job, as the worker does it."""
        work = self.plan.work
        context: Any = SimpleNamespace(additional_context={DATABASE_CONTEXT_KEY: work.database})
        await run_routine.func(context, **{"run_id": str(run_id), USER_ARGUMENT: str(work.user_id)})

    async def next_at(self, at: datetime) -> None:
        """When its routine is due next: its own clock is the real one."""
        await self.rows(
            "UPDATE wakes SET due_at = :at FROM routines r WHERE r.id = routine_id AND r.name = :name RETURNING due_at",
            at=at,
            name=self.routine,
        )

    async def comes(self, at: datetime) -> str:
        """Its time comes. What the run says."""
        await self.next_at(at)
        self.plan.now = at
        return await self.claim()

    async def claim(self) -> str:
        async with self.plan.work.transaction() as session:
            await claim_due_wakes(session, self.plan.now, UP)
        (run,) = await self.rows("SELECT id FROM runs WHERE routine = :name AND status = 'running'", name=self.routine)
        await self.carry_out(run["id"])
        (ended,) = await self.rows("SELECT output FROM runs WHERE id = :id", id=run["id"])
        return ended["output"]

    async def rows(self, query: str, **values: object) -> list[dict[str, Any]]:
        async with self.plan.work.transaction() as session:
            return [dict(each) for each in (await session.execute(text(query), values)).mappings()]

    @property
    def path(self) -> str:
        return "/api/reviews" if self.kind is ReviewKind.WEEKLY else "/api/goals-reviews"

    async def read(self) -> dict[str, Any]:
        """The one open, or else the last."""
        answer = await self.plan.api.api.get(f"{self.path}/latest")
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def send(self, path: str, body: object = None, method: str = "POST", status: int = 200) -> Any:  # noqa: ANN401
        """A write in the open review."""
        review = await self.read()
        url = f"{self.path}/{review['id']}/{path}"
        answer = await self.plan.api.api.request(method, url, json=body, headers=write_headers())
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    async def undo(self, written: dict[str, Any]) -> None:
        undone = await self.plan.api.write(f"/api/activity/{written['change_set_id']}/undo")
        assert undone.status_code == 200, undone.text

    async def cards(self) -> list[dict[str, Any]]:
        inbox = (await self.plan.api.api.get("/api/decisions")).json()
        every = [*inbox["today"], *inbox["this_week"], *inbox["no_rush"]]
        return [each for each in every if each["kind"] == f"reviews.{self.kind}"]

    async def keep_time(self) -> None:
        async with self.plan.work.transaction() as session:
            await keep_time(session, self.plan.client, self.plan.now)
