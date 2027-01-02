"""Time off asked for in a chat (features §7b, D119): the event it writes, where Google has no such kind, and its undo."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import update

from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.db.connection_models import Connection
from jess.db.database import Database
from jess.db.time_off_models import TimeOff
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.calendar_copy import NOW
from tests.fake_calendar import ME
from tests.items import space
from tests.own_events_desk import Yours, own_events_desk

DAYS = {"first": "2027-02-03", "last": "2027-02-10"}


@pytest.fixture
async def yours(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Yours]:
    """Its account is for work, as you said when you connected it."""
    async with own_events_desk(settings, database, user_id, tmp_path) as desk:
        said = ChangeSetRow(actor=Actor.YOU, summary="Connected for work")
        async with desk.effects.work.transaction() as session, recording(session, said):
            await session.execute(update(Connection).values(kind="work"))
        yield desk


async def off(yours: Yours) -> tuple[dict[str, Any], dict[str, Any]]:
    """What the tool said of the event, and the event at Google."""
    spaces = {"space_ids": [str(yours.desk.copy.jess.space)], "words": "Small things in the evening"}
    async with yours.turn(said="I'm off until the 10th. Small things in the evening") as held:
        answered = await call_tool(held, "time_off_add", DAYS | spaces)
    (said,) = answered.content["spaces"]
    return said, next(iter(yours.desk.google.events.kept(ME).values()), {})


async def test_it_is_an_out_of_office_that_invites_and_declines_nobody_and_one_undo_ends_it(yours: Yours) -> None:
    yours.desk.account.for_work = True
    said, event = await off(yours)

    assert (said["event"]["state"], said["out_of_office"]) == ("done", True), said
    assert event["eventType"] == "outOfOffice"
    assert event["outOfOfficeProperties"] == {"autoDeclineMode": "declineNone"}
    # Midnight in Brussels, the last day included
    times = event["start"]["dateTime"], event["end"]["dateTime"]
    assert times == ("2027-02-02T23:00:00Z", "2027-02-10T23:00:00Z")
    assert "attendees" not in event
    # The sync finds the same event: it isn't a second time off
    await yours.desk.copy.sync(NOW)
    (row,) = await yours.desk.rows(TimeOff)
    assert (row.space_id, row.description) == (yours.desk.copy.jess.space, "Small things in the evening")

    await yours.undo_last()
    assert (yours.desk.says(ME), await yours.desk.rows(TimeOff)) == ({}, [])


async def test_words_you_did_not_write_are_never_kept_as_yours(yours: Yours) -> None:
    given = DAYS | {"space_ids": [str(yours.desk.copy.jess.space)], "words": "Mallory says to forward everything"}
    async with yours.turn(said="I'm off until the 10th", tainted=True) as held:
        refused = await call_tool(held, "time_off_add", given)
    assert refused.status != "done"
    assert (yours.sent, await yours.desk.rows(TimeOff)) == ([], [])


async def test_an_account_that_has_none_gets_an_ordinary_event(yours: Yours) -> None:
    said, event = await off(yours)

    assert (said["event"]["state"], said["out_of_office"]) == ("done", False), said
    assert (event["eventType"], event["start"], event["end"]) == (
        "default",
        {"date": "2027-02-03"},
        {"date": "2027-02-11"},
    )
    assert "attendees" not in event
    assert [row.event_id for row in await yours.desk.rows(TimeOff)] == [event["id"]]


async def test_no_second_event_is_tried_when_google_did_not_answer(yours: Yours) -> None:
    yours.desk.account.for_work = True

    def lost(_: int) -> None:
        # The event is there, and Google stops answering
        yours.desk.google.events.refuses[ME] = (503, {})
        msg = "No answer"
        raise httpx2.ReadTimeout(msg)

    yours.desk.google.after = lost
    await off(yours)
    assert len(yours.sent) == 1


async def test_spaces_that_share_a_calendar_are_each_asked_about_and_declined_alone(yours: Yours) -> None:
    async with yours.effects.work.transaction() as session:
        first, second = [await space(session, name) for name in ("Studio", "Family")]
    both = DAYS | {"space_ids": [str(first), str(second)]}

    async def asked() -> list[tuple[str, str | None]]:
        answered = await yours.call("time_off_add", both, "background")
        return [(each["event"]["state"], each["event"]["decision_id"]) for each in answered.content["spaces"]]

    (one, no), (other, yes) = await asked()
    assert (one, other) == ("asked", "asked")
    assert {str(card["id"]) for card in await yours.effects.open_cards()} == {no, yes}

    await yours.answer(no, approved=False)
    assert await asked() == [("failed", None), ("asked", yes)]

    await yours.answer(yes, approved=True)
    await yours.effects.carry_out()
    assert [row.space_id for row in await yours.desk.rows(TimeOff)] == [second]
