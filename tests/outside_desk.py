"""Someone else's words, for a test to put in the calendar and look for in what the models read."""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx2
from sqlalchemy import select

from jess.commands import Actor, execute
from jess.commands.calendars.reading import EventsRead
from jess.commands.calendars.saving import save_events
from jess.commands.calendars.syncing import period_to_copy
from jess.commands.connections.commands import SaveCalendars
from jess.db.chat_models import Chat
from jess.db.models import CalendarRow
from jess.jobs import Work
from jess.providers.events import CalendarEvent, EventStatus, ReadEvents
from tests.fake_openrouter import Reply, calls_all

NOW = datetime(2026, 12, 24, tzinfo=UTC)
WEEK = {"starts_at": NOW.isoformat(), "ends_at": (NOW + timedelta(days=7)).isoformat()}
_MARKED = re.compile(r"<<outside ([0-9a-f]{16})>>.*?<<end outside \1>>", re.DOTALL)


async def invite(work: Work, title: str, description: str = "", dates: int = 1) -> None:
    """An event Mallory sent, on so many days."""
    async with work.transaction() as session:
        account = await SaveCalendars.example(session)
        await execute(session, account, actor=Actor.JESS)
        query = select(CalendarRow).where(CalendarRow.connection_id == account.connection_id)
        calendar = (await session.execute(query)).scalar_one()
        events = tuple(
            CalendarEvent(
                external_id=f"invitation-{day}",
                title=title,
                description=description,
                author="mallory@example.org",
                starts_at=NOW + timedelta(days=day, hours=10),
                ends_at=NOW + timedelta(days=day, hours=11),
                busy=True,
                status=EventStatus.CONFIRMED,
                etag="1",
            )
            for day in range(dates)
        )
        read = EventsRead(ReadEvents(events=events, token="1"), whole=period_to_copy(NOW))  # noqa: S106
        await save_events(session, calendar, read, frozenset(), NOW)


def read_week() -> Reply:
    return calls_all(("calendar_read", WEEK))


async def tainted(work: Work, chat_id: str) -> bool:
    async with work.transaction() as session:
        return (await session.get_one(Chat, UUID(chat_id))).tainted


def _texts(value: Any) -> list[str]:  # noqa: ANN401 - JSON
    if isinstance(value, str):
        return [value]
    each = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [text for one in each for text in _texts(one)]


def read_by_models(calls: list[httpx2.Request]) -> str:
    """All that the models were sent, but for the checks."""
    return "\n".join(text for call in calls for text in _texts(json.loads(call.content)["messages"]))


def unmarked_in(calls: list[httpx2.Request]) -> str:
    """The same, without what is between marks."""
    return _MARKED.sub("", read_by_models(calls))
