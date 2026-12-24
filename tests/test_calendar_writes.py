"""
Writing in your calendars (tech §3.6, §5.1): sets of events, all or none, and their undo.

Jess's code, its API and the real `secrets` service, with a fake Google beyond it.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import httpx2
import pytest

from jess.commands import Actor
from jess.commands.calendars.commands import LinkBlocks
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.settling import settle
from jess.commands.calendars.writes import CalendarWriteFailedError, EventWrite, Left, Reason, new_event_id
from jess.commands.calendars.writing import write_events
from jess.db.database import Database
from jess.db.models import CalendarWrite, ChangeSet, PlannedBlock
from jess.providers.problems import Problem
from jess.providers.writing import EventContent
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.calendar_desk import Desk, calendar_desk, content
from tests.fake_calendar import ME

LOST = httpx2.ConnectError("no answer")


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with calendar_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


@pytest.fixture
async def ready(desk: Desk) -> Desk:
    desk.jess = (await desk.set_up())["calendar_id"]
    desk.google.writes.clear()
    return desk


async def test_a_set_is_written_marked_and_undone_as_one(ready: Desk) -> None:
    block, travel, item = new_event_id(), new_event_id(), uuid.uuid7()
    ready.google.events.put(ME, {"id": "yours", "etag": '"1"', "summary": "Dentist"})

    planned = await ready.write((block, content("Outline", item=item)), (travel, content("Bike", 8)), main=[travel])

    assert ready.says(ready.jess) == {block: "Outline"}
    assert ready.says(ME) == {"yours": "Dentist", travel: "Bike"}
    kept = ready.google.events.kept(ready.jess)[block]
    assert kept["extendedProperties"] == {"private": {"jess_item": str(item)}}
    linked = {(row.google_calendar_id, row.google_event_id) for row in await ready.rows(PlannedBlock)}
    assert linked == {(ready.jess, block), (ME, travel)}

    # Moved, one deleted; then each change undone in its turn, the last first
    changed = await ready.write((block, content("Outline, part 2", 14, item)), (travel, None), main=[travel])
    assert (ready.says(ready.jess), ready.says(ME)) == ({block: "Outline, part 2"}, {"yours": "Dentist"})
    assert (await ready.undo(changed)).status_code == 200
    assert (ready.says(ready.jess), ready.says(ME)) == ({block: "Outline"}, {"yours": "Dentist", travel: "Bike"})
    assert ready.google.events.kept(ready.jess)[block]["start"] == kept["start"]
    assert (await ready.undo(planned)).status_code == 200
    assert (ready.says(ready.jess), ready.says(ME)) == ({}, {"yours": "Dentist"})
    assert {row.google_event_id for row in await ready.rows(PlannedBlock)} == {None}
    assert (await ready.undo(planned)).json()["error"] == "already_undone"


async def test_an_event_changed_since_it_was_read_is_neither_changed_nor_deleted(ready: Desk) -> None:
    first, second = new_event_id(), new_event_id()
    await ready.write((first, content("Outline")), (second, content("Review", 11)))
    stale = ready.google.events.kept(ready.jess)[second]["etag"]
    ready.google.edit(ready.jess, second, summary="Review with Sam")
    ready.google.writes.clear()

    for to in (content("Later", 15), None):
        with pytest.raises(CalendarWriteFailedError) as failed:
            await _with_etag(ready, second, to, stale)
        assert (failed.value.reason, failed.value.left) == (Reason.CHANGED, ())
    assert ready.google.writes == []


@pytest.mark.parametrize("change", ["edited", "deleted"])
@pytest.mark.parametrize("to", [content("Later", 15), None], ids=["changing", "deleting"])
async def test_an_event_changed_between_the_reading_and_the_write_stays_as_you_left_it(
    ready: Desk, change: str, to: EventContent | None
) -> None:
    first, second = new_event_id(), new_event_id()
    await ready.write((first, content("Outline")), (second, content("Review", 11)))
    _change_after_the_next_write(ready, second, change)

    with pytest.raises(CalendarWriteFailedError) as failed:
        await ready.write((first, content("Moved", 16)), (second, to))

    # Jess never wrote it, so it isn't taken back, nor named as left
    assert (failed.value.reason, failed.value.left) == (Reason.CHANGED, ())
    assert ready.says(ready.jess) == {first: "Outline"} | ({second: "Mine now"} if change == "edited" else {})


def _change_after_the_next_write(desk: Desk, event_id: str, change: str) -> None:
    """You change the event at Google while Jess writes another one."""
    desk.google.writes.clear()

    def meanwhile(number: int) -> None:
        if number == 1 and change == "edited":
            desk.google.edit(desk.jess, event_id, summary="Mine now")
        elif number == 1:
            desk.google.remove(desk.jess, event_id)

    desk.google.after = meanwhile


async def _with_etag(desk: Desk, event_id: str, to: EventContent | None, etag: str) -> None:
    async with desk.copy.database.transaction(user_id=desk.copy.user) as session:
        calendar = await jess_calendar(session)
        assert calendar is not None
        write = EventWrite(calendar, event_id, to, etag=etag)
        command = await LinkBlocks.example(session)
        await write_events(session, desk.copy.jess.secrets, [write], command, actor=Actor.JESS, now=NOW)


@pytest.mark.parametrize("answer", ["refused", "lost"])
async def test_a_failure_in_the_middle_leaves_nothing_behind(ready: Desk, answer: str) -> None:
    kept, gone, new = new_event_id(), new_event_id(), new_event_id()
    await ready.write((kept, content("Outline")), (gone, content("Review", 11)))
    ready.google.writes.clear()
    before, blocks = ready.says(ready.jess), await ready.rows(PlannedBlock)

    def fail(number: int) -> httpx2.Response | None:
        if number != 3:
            return None
        if answer == "lost":
            raise LOST
        return httpx2.Response(403, json={"error": {"errors": [{"reason": "rateLimitExceeded"}]}})

    ready.google.before = fail
    with pytest.raises(CalendarWriteFailedError) as failed:
        await ready.write((kept, content("Moved", 15)), (gone, None), (new, content("New", 17)))

    assert (failed.value.reason, failed.value.left) == (Reason.ACCOUNT, ())
    assert failed.value.problem is not None
    assert failed.value.problem.problem is (Problem.UNREACHABLE if answer == "lost" else Problem.RATE_LIMITED)
    assert ready.says(ready.jess) == before
    # Two written, one that failed, two taken back: the one without an answer wasn't sent again
    assert len(ready.google.writes) == 5
    assert [row.google_event_id for row in await ready.rows(PlannedBlock)] == [row.google_event_id for row in blocks]


async def test_a_write_whose_answer_is_lost_is_found_and_not_made_twice(ready: Desk) -> None:
    def lose(_: int) -> None:
        raise LOST

    ready.google.after = lose
    event_id = new_event_id()
    await ready.write((event_id, content("Outline")))

    assert (ready.says(ready.jess), len(ready.google.writes)) == ({event_id: "Outline"}, 1)


async def test_an_event_becomes_a_whole_day_and_back(ready: Desk) -> None:
    event_id, item = new_event_id(), uuid.uuid7()
    await ready.write((event_id, content("Outline", item=item)))
    timed = ready.google.events.kept(ready.jess)[event_id]["start"]
    day = NOW.date() + timedelta(days=7)

    moved = await ready.write(
        (event_id, EventContent(item_id=item, title="Outline", starts_on=day, ends_on=day + timedelta(days=1)))
    )

    assert ready.google.events.kept(ready.jess)[event_id]["start"] == {"date": day.isoformat()}
    assert (await ready.undo(moved)).status_code == 200
    assert ready.google.events.kept(ready.jess)[event_id]["start"] == timed


async def test_what_cannot_be_taken_back_is_named_and_told_in_activity(ready: Desk) -> None:
    first, second = new_event_id(), new_event_id()

    def fail(number: int) -> httpx2.Response | None:
        if number != 2:
            return None
        # You take the first one over while the second fails
        ready.google.edit(ready.jess, first, summary="Mine now")
        return httpx2.Response(500)

    ready.google.before = fail
    with pytest.raises(CalendarWriteFailedError) as failed:
        await ready.write((first, content("Outline")), (second, content("Review", 11)))

    (left,) = failed.value.left
    assert (left.event_id, left.was, left.why) == (first, "added", Left.CHANGED)
    assert ready.says(ready.jess) == {first: "Mine now"}
    told = [row.failure for row in await ready.rows(ChangeSet) if row.failure]
    assert len(told) == 1
    assert "Outline" in told[0]


async def test_a_set_cut_short_is_checked_and_taken_back(ready: Desk) -> None:
    kept, new = new_event_id(), new_event_id()
    await ready.write((kept, content("Outline")))

    class Stopped(BaseException):
        """The process ends: nothing of Jess's runs any more."""

    def stop(number: int) -> None:
        if number == len(ready.google.writes) == 3:
            raise Stopped

    ready.google.after = stop
    with pytest.raises(BaseException) as stopped:  # noqa: PT011 - anyio may group it
        await ready.write((kept, content("Moved", 15)), (new, content("New", 17)))
    assert not isinstance(stopped.value, Exception)
    assert ready.says(ready.jess) == {kept: "Moved", new: "New"}

    for minutes, says in ((1, {kept: "Moved", new: "New"}), (6, {kept: "Outline"})):
        async with ready.copy.database.transaction(user_id=ready.copy.user) as session:
            await settle(session, ready.copy.jess.secrets, NOW + timedelta(minutes=minutes))
        assert ready.says(ready.jess) == says
    assert {row.state for row in await ready.rows(CalendarWrite)} == {"done", "taken_back"}


@pytest.mark.parametrize("change", ["edited", "deleted"])
async def test_undo_is_refused_once_the_event_changed_and_changes_nothing(ready: Desk, change: str) -> None:
    first, second = new_event_id(), new_event_id()
    planned = await ready.write((first, content("Outline")), (second, content("Review", 11)))
    if change == "edited":
        ready.google.edit(ready.jess, first, colorId="5")
    else:
        ready.google.remove(ready.jess, first)
    before = ready.says(ready.jess)

    refused = await ready.undo(planned)

    assert (refused.status_code, refused.json()["error"]) == (409, "changed_since")
    assert ready.says(ready.jess) == before
    assert {row.google_event_id for row in await ready.rows(PlannedBlock)} == {first, second}


@pytest.mark.parametrize("change", ["edited", "deleted"])
async def test_undo_is_refused_when_an_event_changes_while_it_runs(ready: Desk, change: str) -> None:
    first, second = new_event_id(), new_event_id()
    planned = await ready.write((first, content("Outline")), (second, content("Review", 11)))
    # The last one is put back first
    _change_after_the_next_write(ready, first, change)

    refused = await ready.undo(planned)

    assert (refused.status_code, refused.json()["error"]) == (409, "changed_since")
    assert ready.says(ready.jess) == {second: "Review"} | ({first: "Mine now"} if change == "edited" else {})


async def test_an_event_you_made_in_the_jess_calendar_is_put_back_without_an_item(ready: Desk) -> None:
    times = {"start": {"dateTime": "2027-01-04T09:00:00Z"}, "end": {"dateTime": "2027-01-04T10:00:00Z"}}
    ready.google.events.put(ready.jess, {"id": "yours", "etag": '"1"', "summary": "Read"} | times)

    changed = await ready.write(("yours", content("Read, part 2", 14)))

    assert (await ready.undo(changed)).status_code == 200
    kept = ready.google.events.kept(ready.jess)["yours"]
    assert (kept["summary"], kept["extendedProperties"], kept["start"]) == ("Read", {"private": {}}, times["start"])
