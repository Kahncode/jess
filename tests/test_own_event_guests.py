"""Inviting people to your events, and removing them (D39), from the tool to the fake Google."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from jess.db.connection_models import CalendarRow
from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_calendar import ME, SAM
from tests.own_events_desk import Yours, january, own_events_desk

ANNA = "anna@example.org"


@pytest.fixture
async def yours(settings: JessSettings, database: Database, user_id: uuid.UUID, tmp_path: Path) -> AsyncIterator[Yours]:
    async with own_events_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def _named(yours: Yours, tool: str, *guests: str) -> None:
    named = {"event_id": await yours.id_of(), "guests": [{"address": each} for each in guests]}
    asked = await yours.call(tool, named)
    assert (asked.status, asked.content["state"]) == ("done", "asked"), asked.content


async def test_inviting_and_removing_name_everyone_who_is_emailed_and_keep_the_answers(yours: Yours) -> None:
    sam = {"email": SAM, "responseStatus": "accepted", "displayName": "Sam"}
    yours.put(attendees=[{"email": ME, "responseStatus": "accepted"}, sam], description="Bring the X-rays")

    await _named(yours, "event_invite", ANNA, ME)
    facts = await yours.facts()
    # Whom it invites, what they get to read, and all who are emailed
    assert ("Invites", ANNA) in facts
    assert ("Description", "Bring the X-rays") in facts
    assert ("Google emails", "2 guests") in facts
    assert yours.sent == []
    await yours.yes()
    await yours.effects.carry_out()
    there = {each["email"]: each for each in yours.at_google()["attendees"]}
    assert set(there) == {ME, SAM, ANNA}
    assert (there[SAM]["responseStatus"], there[SAM]["displayName"]) == ("accepted", "Sam")
    assert yours.sent[-1].url.params["sendUpdates"] == "all"

    await _named(yours, "event_remove_guests", SAM)
    await yours.yes()
    await yours.effects.carry_out()
    assert {each["email"] for each in yours.at_google()["attendees"]} == {ME, ANNA}


async def test_a_new_event_with_guests_asks_and_dont_ask_again_names_them_alone(yours: Yours) -> None:
    calendar = next(each.id for each in await yours.desk.rows(CalendarRow) if each.main)
    await yours.allow("calendar.create_with_guests", ANNA)

    async def invite(day: int, *guests: str) -> str:
        new = {"calendar_id": str(calendar), "title": "Call", "guests": [{"address": each} for each in guests]}
        made = await yours.call("event_create", new | {"starts_at": january(day, 9), "ends_at": january(day, 10)})
        return made.content["state"]

    assert await invite(5, ANNA, SAM) == "asked"
    (card,) = await yours.effects.open_cards()
    assert ("Google emails", f"{ANNA}, {SAM}") in await yours.facts()
    assert yours.sent == []
    # Neither has a name Jess could show
    assert card["payload"]["tick"] == f"Don't ask again to create events with {ANNA} and {SAM}"
