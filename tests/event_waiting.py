"""An account with one event, Dentist, and reminders waiting on it, at a time of the test's own."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.conditions.polling import check_condition
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.models import CalendarEventRow, Condition, Decision
from jess.jobs import defer
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from tests.calendar_desk import Desk, calendar_desk
from tests.conftest import write_headers
from tests.fake_calendar import ME, event

# Far enough ahead that no wake is ever written in the past by the database's clock. In Brussels, UTC+1
NOW = datetime(2090, 1, 2, 9, tzinfo=UTC)
UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))
FRIDAY = datetime(2090, 1, 6, 8, tzinfo=UTC)
START, END = "2090-01-02T10:00:00Z", "2090-01-02T11:00:00Z"
AFTER_END = datetime(2090, 1, 2, 11, 1, tzinfo=UTC)


def dentist(start: str = START, end: str = END, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    return event("dentist", start, end, **({"summary": "Dentist", "location": "Rue Haute 5"} | more))


class Waiting:
    """An account with one event, and reminders waiting on it, at the test's time."""

    def __init__(self, desk: Desk, settings: JessSettings, monkeypatch: pytest.MonkeyPatch) -> None:
        self.desk, self.settings, self.at = desk, settings, NOW
        monkeypatch.setattr(clock, "now", lambda: self.at)

    async def sync(self, at: datetime) -> None:
        self.at = at
        await self.desk.copy.sync(at)

    async def set(self, kind: str, title: str = "Dentist", event_id: str | None = None) -> UUID:
        """A reminder on a new item, waiting on the event so called. Its condition's id."""
        api = self.desk.copy.jess.api
        found = event_id or next(str(row.id) for row in await self.desk.rows(CalendarEventRow) if row.title == title)
        body = {"title": "Pick up Sam", "space_id": str(self.desk.copy.jess.space)}
        item = (await api.post("/api/items", json=body, headers=write_headers())).json()["value"]["id"]
        when = {"kind": "condition", "condition": {"kind": kind, "event_id": found}, "deadline": FRIDAY.isoformat()}
        self.answer = await api.post(f"/api/items/{item}/reminders", json={"when": when}, headers=write_headers())
        return UUID(self.answer.json()["value"]["condition"]["id"]) if self.answer.status_code == 200 else uuid.uuid7()

    async def check(self, condition_id: UUID, at: datetime | None = None) -> str | None:
        """Check it as its job does. By what it fired, None while it waits."""
        self.at = at or self.at
        async with self.desk.copy.database.transaction(user_id=self.desk.copy.user) as session:
            await defer(session, check_condition, condition_id=str(condition_id))
        await run_worker(self.settings, wait=False, install_signal_handlers=False)
        async with self.desk.copy.database.transaction(user_id=self.desk.copy.user) as session:
            return (await session.execute(select(Condition.fired_by).where(Condition.id == condition_id))).scalar_one()

    async def automation(self) -> dict[str, Any]:
        """The one reminder, as Automations lists it."""
        listed = (await self.desk.copy.jess.api.get("/api/automations")).json()
        (reminder,) = [each for each in listed if each["kind"] == "reminder"]
        return reminder

    async def run_worker_at(self, at: datetime) -> None:
        """Claim what is due, and run it with a new worker, as after a restart."""
        self.at = at
        async with self.desk.copy.database.transaction(user_id=self.desk.copy.user) as session:
            await claim_due_wakes(session, at, UP)
        await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def lines(self) -> list[str]:
        """Why each reminder came, once the worker delivered it."""
        await self.run_worker_at(self.at)
        await self.run_worker_at(self.at)
        async with self.desk.copy.database.transaction(user_id=self.desk.copy.user) as session:
            query = select(Decision.payload).where(Decision.kind == "reminders.due").order_by(Decision.created_at)
            return [payload["line"] for payload in (await session.execute(query)).scalars()]


@asynccontextmanager
async def waiting_on_dentist(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Waiting]:
    async with calendar_desk(settings, database, user_id, folder) as desk:
        waiting = Waiting(desk, settings, monkeypatch)
        desk.google.events.put(ME, dentist())
        await waiting.sync(NOW)
        yield waiting
