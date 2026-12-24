"""The Jess calendar (tech §5.1): made once, found again, never taken without your yes; and its test calls."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import text

from jess.commands import Actor
from jess.commands.calendars.writes import new_event_id
from jess.commands.layer import ChangeSetRow, recording
from jess.db.database import Database
from jess.db.models import CalendarRow, CalendarWrite, Connection, ConnectionRead
from jess.settings import JessSettings
from shared.calendar_contract import marker_of
from tests.calendar_desk import Desk, calendar_desk, content
from tests.fake_calendar_writes import entry


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with calendar_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def forget_account(desk: Desk) -> None:
    """Remove the account as Settings will (#105): its connection, its calendars and their copy."""
    async with desk.copy.database.transaction(user_id=desk.copy.user) as session:
        async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Removed the account")):
            for table in (ConnectionRead, CalendarRow, Connection):
                await session.execute(text(f"DELETE FROM {table.__tablename__}"))  # noqa: S608
        for held in await desk.copy.jess.secrets.held(desk.copy.user):
            await desk.copy.jess.secrets.delete(desk.copy.user, held.id)


async def test_the_jess_calendar_is_made_once_and_found_again_renamed_after_its_account_was_removed(
    desk: Desk,
) -> None:
    made = await desk.set_up()
    calendar = desk.google.calendars[made["calendar_id"]]
    assert (made["state"], calendar["summary"]) == ("made", "Jess")
    assert marker_of(desk.copy.user) in calendar["description"]

    # You rename it, and empty its description: its id is enough
    calendar |= {"summary": "Work blocks", "description": ""}
    await forget_account(desk)
    desk.copy.account = UUID(await desk.copy.jess.add())
    await desk.copy.jess.sign_in(str(desk.copy.account), "1001")

    assert await desk.set_up() == made | {"state": "ready"}
    assert len(desk.google.calendars) == 1
    event_id = new_event_id()
    await desk.write((event_id, content("Outline")))
    assert desk.says(made["calendar_id"]) == {event_id: "Outline"}


async def test_a_calendar_with_this_instances_mark_is_found_without_its_id(desk: Desk) -> None:
    # Made, then Jess stopped before it kept the id. Someone else's copy of the mark isn't yours to write in
    desk.google.calendars |= {
        "theirs": entry("theirs", "Jess", marker_of(desk.copy.user), role="writer"),
        "marked": entry("marked", "Blocks", f"Planned.\n{marker_of(desk.copy.user)}"),
    }

    assert await desk.set_up() | {"candidates": []} == {
        "state": "ready",
        "calendar_id": "marked",
        "candidates": [],
        "problem": None,
    }


@pytest.mark.parametrize("answer", ["use", "make_new"])
async def test_a_calendar_only_called_jess_or_of_another_instance_is_used_after_your_yes_alone(
    desk: Desk, answer: str
) -> None:
    desk.google.calendars |= {
        "named": entry("named", "Jess"),
        "other": entry("other", "Old one", marker_of(uuid.uuid7())),
        "work": entry("work", "Work"),
    }

    asked = await desk.set_up()

    assert (asked["state"], asked["calendar_id"]) == ("ask", None)
    assert [(each["calendar_id"], each["why"]) for each in asked["candidates"]] == [
        ("named", "name"),
        ("other", "another_jess"),
    ]
    # A yes to a calendar that was never proposed is none
    assert (await desk.set_up(use="work"))["state"] == "ask"
    assert (len(desk.google.writes), await desk.rows(CalendarWrite)) == (0, [])

    said = await desk.set_up(**({"use": "named"} if answer == "use" else {"make_new": True}))

    assert said["state"] == ("ready" if answer == "use" else "made")
    assert (said["calendar_id"] == "named") == (answer == "use")
    event_id = new_event_id()
    await desk.write((event_id, content("Outline")))
    assert desk.says(said["calendar_id"]) == {event_id: "Outline"}


async def test_the_test_calls_say_what_works_and_leave_nothing(desk: Desk) -> None:
    async def test() -> dict[str, Any]:
        tried = await desk.copy.jess.write(f"/api/connections/{desk.copy.account}/test-writes")
        assert tried.status_code == 200, tried.text
        return tried.json()["value"]

    assert (await test())["jess_calendar"]["state"] == "not_here"
    calendar = (await desk.set_up())["calendar_id"]
    desk.google.writes.clear()

    works = await test()

    assert (works["jess_calendar"]["state"], works["travel"]["state"]) == ("works", "works")
    assert ([each.method for each in desk.google.writes], desk.says(calendar)) == (["POST", "DELETE"], {})

    await desk.copy.jess.sign_in(str(desk.copy.account), "1001", without="calendar.events.owned")
    desk.google.before = lambda _: httpx2.Response(429)
    fails = await test()
    assert (fails["jess_calendar"]["state"], fails["jess_calendar"]["problem"]["problem"]) == ("failed", "rate_limited")
    assert fails["travel"]["problem"] == {
        "problem": "permission_missing",
        "permission": "own_events_write",
        "api": None,
        "project": None,
    }
