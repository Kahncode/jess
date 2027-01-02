"""Your own events at a fake Google, and the runs that change them, for a test."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
from sqlalchemy import select

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ApproveAnswer
from jess.commands.runs.leases import HeldRun, finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import CalendarWrite
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import JessSettings
from jess.tools.executor import Answered, call_tool
from shared.sign_in_contract import Provider, connection_name
from tests.agent_run import Trigger
from tests.calendar_copy import NOW
from tests.calendar_desk import Desk, calendar_desk
from tests.effect_desk import EffectDesk, Things
from tests.fake_calendar import ME, event
from tests.fake_openrouter import FakeOpenRouter

SERIES = {"recurringEventId": "dentist", "iCalUID": "dentist@google.com"}


def january(day: int, hour: int) -> str:
    return datetime(2027, 1, day, hour, tzinfo=UTC).isoformat()


@dataclass
class Yours:
    desk: Desk
    effects: EffectDesk

    @property
    def sent(self) -> list[httpx2.Request]:
        return self.desk.google.writes

    def at_google(self, name: str = "dentist") -> dict[str, Any]:
        return self.desk.google.events.kept(ME)[name]

    def starts(self, name: str = "dentist") -> str:
        return datetime.fromisoformat(self.at_google(name)["start"]["dateTime"]).isoformat()

    def put(self, name: str = "dentist", day: int = 4, **more: Any) -> None:  # noqa: ANN401
        """From 14:00 to 15:00, UTC."""
        self.desk.google.events.put(ME, event(name, january(day, 14), january(day, 15), **more))

    async def series(self) -> None:
        """Every Monday, from the 4th."""
        self.put(recurrence=["RRULE:FREQ=WEEKLY"])
        self.put("dentist_1", 4, **SERIES)
        self.put("dentist_2", 11, **SERIES)

    async def id_of(self, name: str = "dentist") -> str:
        """In Jess, after a sync."""
        await self.desk.copy.sync(NOW)
        async with self.effects.work.transaction() as session:
            query = select(CalendarEventRow.id).where(CalendarEventRow.external_id == name)
            return str((await session.execute(query)).scalar_one())

    async def call(self, tool: str, given: dict[str, Any], trigger: Trigger = "chat") -> Answered:
        async with self.turn(trigger) as held:
            return await call_tool(held, tool, given)

    @asynccontextmanager
    async def turn(
        self, trigger: Trigger = "chat", said: str = "Move it", *, tainted: bool = False
    ) -> AsyncIterator[HeldRun]:
        """A run of its own, finished after: a chat's answers a message you wrote now."""
        async with self.effects.run(trigger, said=said, tainted=tainted) as held:
            yield held
            await finish(held, Outcome(result=RunResult.SILENT, output="Done"))

    async def move(
        self, name: str = "dentist", to: str | None = None, trigger: Trigger = "chat", *, part: str | None = None
    ) -> Answered:
        """To 16:00 on the same day, unless told otherwise."""
        given = {"event_id": await self.id_of(name), "starts_at": to or january(4, 16)}
        return await self.call("event_move", given | {"part": part}, trigger)

    async def yes(self) -> None:
        """To the only open card."""
        (card,) = await self.effects.open_cards()
        await self.answer(str(card["id"]), approved=True)

    async def answer(self, decision_id: str | None, *, approved: bool) -> None:
        """To this open card."""
        (card,) = [each for each in await self.effects.open_cards() if str(each["id"]) == decision_id]
        said = AnswerDecision(decision_id=card["id"], version=card["version"], answer=ApproveAnswer(approved=approved))
        async with self.effects.work.transaction() as session:
            await execute(session, said, actor=Actor.YOU)

    async def allow(self, action: str, recipient: str | None = None) -> None:
        connection = connection_name(Provider.GOOGLE, self.desk.copy.account)
        await self.effects.allow(recipient, action=action, connection=connection)

    async def facts(self) -> list[tuple[str, str]]:
        """Of the only open card."""
        (card,) = await self.effects.open_cards()
        return [(each["label"], each["value"]) for each in card["payload"]["facts"]]

    async def undo_last(self) -> None:
        *_, noted = await self.desk.rows(CalendarWrite)
        undone = await self.desk.undo(noted.change_set_id)
        assert undone.status_code == 200, undone.text


@asynccontextmanager
async def own_events_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path
) -> AsyncIterator[Yours]:
    """With no model: the safety checker, asked, gives no answer."""
    async with calendar_desk(settings, database, user_id, folder, tells_guests=True) as desk:
        jess = desk.copy.jess
        effects = EffectDesk(Work(database, user_id), jess.secrets, Things(), FakeOpenRouter(), jess.space, uuid7())
        yield Yours(desk, effects)
