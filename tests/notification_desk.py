"""Jess with a device, a clock the test sets and your windows, for the tests of what may interrupt you."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute
from jess.commands.decisions.examples import register_examples
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.decisions.views import DecisionView
from jess.commands.notifications.passing import pass_over
from jess.commands.routines.commands import AddRoutine
from jess.commands.runs.routines import TurnOnRoutine
from jess.commands.scheduling.windows import AddWindow
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from tests.conftest import write_headers
from tests.fake_push import Device
from tests.push_desk import PushDesk
from tests.test_routine_schedule import hours

# Far ahead, so that no real time decides: Monday the 6th of January 2031, in UTC
MONDAY = datetime.fromisoformat("2031-01-06T12:00:00+00:00")
QUESTION = "examples.priority"


class NotificationDesk:
    def __init__(self, push: PushDesk, phone: AsyncClient, device: Device, monkeypatch: pytest.MonkeyPatch) -> None:
        self.push, self.phone, self.device, self.now = push, phone, device, MONDAY
        monkeypatch.setattr(clock, "now", lambda: self.now)
        register_examples()

    async def settle(self) -> None:
        """You are in UTC, with one window: weekdays from 9 to 18."""
        weekly = hours(*((day, "09:00", "18:00") for day in range(5)))
        await self.run(ChangeSettings(home_time_zone="UTC"))
        await self.run(AddWindow(name="Days", hours=weekly))

    async def run(self, command: Any, actor: Actor = Actor.YOU) -> Any:  # noqa: ANN401 - any command's
        async with self.push.work.transaction() as session:
            return await execute(session, command, actor=actor)

    async def ask(self, title: str, by: timedelta | None = timedelta(hours=1), **more: Any) -> DecisionView | None:  # noqa: ANN401
        """A card, to be decided by a time from now."""
        options = [Option(key="urgent", label="Urgent"), Option(key="low", label="Low")]
        given = {"kind": QUESTION, "matter_key": title, "decide_by": None if by is None else self.now + by} | more
        raised = RaiseDecision(
            payload=ChoosePayload(title=title, line="They **close** soon.", options=options), **given
        )
        return (await self.run(raised, Actor.JESS)).value

    async def close(self, card: DecisionView | None, how: str = "dismiss") -> dict[str, Any]:
        assert card is not None
        body: dict[str, Any] = {"version": card.version}
        body |= {} if how == "dismiss" else {"answer": {"template": "choose", "option": "low"}}
        return await self.write("POST", f"decisions/{card.id}/{how}", body)

    async def later(self, by: timedelta = timedelta(minutes=2)) -> list[str]:
        """The clock moves on, and what is due then is looked at: the titles that reached the phone."""
        self.now += by
        before = len(self.device.messages)
        async with self.push.work.transaction() as session:
            await pass_over(session, self.now)
        await self.push.send(await self.push.rows("SELECT id FROM push_messages ORDER BY id"))
        return [each["title"] for each in self.device.messages[before:]]

    async def write(self, method: str, path: str, body: object = None) -> dict[str, Any]:
        answer = await self.phone.request(method, f"/api/{path}", json=body, headers=write_headers())
        assert answer.is_success, answer.text
        return answer.json() if answer.content else {}

    async def read(self, path: str) -> Any:  # noqa: ANN401 - as JSON
        return (await self.phone.get(f"/api/{path}")).json()

    async def listed(self) -> dict[str, dict[str, Any]]:
        """Each candidate, by its title."""
        return {each["title"]: each for each in reversed(await self.read("notifications"))}

    async def check_in(self, at: datetime) -> str:
        """A check-in of yours, on and next at that time: its routine."""
        async with self.push.work.transaction() as session:
            routine = (await execute(session, await AddRoutine.example(session), actor=Actor.YOU)).value
            tried = await self._ran(session, routine.runs_as, "test_fire")
            await execute(session, TurnOnRoutine(name=routine.runs_as, run_id=tried), actor=Actor.JESS)
            await session.execute(text("UPDATE wakes SET due_at = :at"), {"at": at})
        return routine.runs_as

    async def checked_in(self, routine: str, next_at: datetime) -> UUID:
        async with self.push.work.transaction() as session:
            run = await self._ran(session, routine, "wake")
            await session.execute(text("UPDATE wakes SET due_at = :at"), {"at": next_at})
        return run

    async def _ran(self, session: AsyncSession, routine: str, trigger: str) -> UUID:
        ran = (
            "INSERT INTO runs (id, user_id, kind, trigger, routine, status, result, output, job_id, wake_id, started_at, finished_at)"
            " VALUES (:id, jess_user_id(), 'script', :trigger, :routine, 'finished', 'deliver', 'Your day.', 1,"
            " (SELECT id FROM wakes WHERE :trigger = 'wake' LIMIT 1), :at, :at)"
        )
        values = {"id": uuid7(), "trigger": trigger, "routine": routine, "at": self.now}
        await session.execute(text(ran), values)
        return values["id"]
