"""
Writing in your calendars (tech §3.6, §5.1): the Jess calendar, sets of events all or none, and their undo.

Jess's code, its API and the real `secrets` service, with a fake Google beyond it.
"""

import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor
from jess.commands.calendars.commands import BlockEvent, LinkBlocks, example_block
from jess.commands.calendars.jess_calendar import jess_calendar, main_calendar
from jess.commands.calendars.settling import settle
from jess.commands.calendars.writes import CalendarWriteFailedError, EventWrite, Left, Reason, new_event_id
from jess.commands.calendars.writing import write_events
from jess.commands.layer import ChangeSetRow, Done, recording
from jess.db.database import Database
from jess.db.models import CalendarRow, CalendarWrite, ChangeSet, Connection, ConnectionRead, PlannedBlock
from jess.providers.problems import Problem
from jess.providers.writing import EventContent
from jess.settings import JessSettings
from shared.calendar_contract import marker_of
from tests.calendar_copy import NOW, Copy
from tests.connected_jess import connected_jess
from tests.fake_calendar import ME
from tests.fake_calendar_writes import FakeWrites, entry

LOST = httpx2.ConnectError("no answer")


def content(title: str, hour: int = 9, item: UUID | None = None) -> EventContent:
    starts_at = NOW.replace(hour=hour) + timedelta(days=7)
    return EventContent(
        item_id=item or uuid.uuid7(), title=title, starts_at=starts_at, ends_at=starts_at + timedelta(hours=1)
    )


@dataclass
class Desk:
    """A connected account with its Jess calendar, and a planned block for each event written."""

    copy: Copy
    jess: str

    @property
    def google(self) -> FakeWrites:
        return self.copy.jess.google.writes

    def says(self, calendar: str) -> dict[str, str]:
        """Each event's title at Google, by id."""
        return {key: each["summary"] for key, each in self.google.events.kept.get(calendar, {}).items()}

    async def set_up(self, **answer: Any) -> dict[str, Any]:  # noqa: ANN401
        done = await self.copy.jess.write(f"/api/connections/{self.copy.account}/jess-calendar", answer)
        assert done.status_code == 200, done.text
        return done.json()["value"]

    async def write(self, *wanted: tuple[str, EventContent | None], main: Sequence[str] = ()) -> UUID:
        """Bring each event to its content, those in `main` in the main calendar. The change set."""
        async with self.copy.database.transaction(user_id=self.copy.user) as session:
            own, yours = await jess_calendar(session), await main_calendar(session, self.copy.account)
            assert own is not None
            assert yours is not None
            writes, links = [], []
            for event_id, to in wanted:
                calendar = yours if event_id in main else own
                kept = self.google.events.kept.get(calendar.external_id, {}).get(event_id)
                writes.append(EventWrite(calendar, event_id, to, etag=kept["etag"] if kept else None))
                query = select(PlannedBlock.id).where(PlannedBlock.google_event_id == event_id)
                block = (await session.execute(query)).scalar_one_or_none() or await example_block(session)
                calendar_id = calendar.external_id if to else None
                links.append(BlockEvent(block_id=block, calendar_id=calendar_id, event_id=event_id if to else None))
            client = self.copy.jess.secrets
            command = _Plan(links=tuple(links), summary="Planned your week")
            done = await write_events(session, client, writes, command, actor=Actor.JESS, now=NOW)
        assert done.change_set_id is not None
        return done.change_set_id

    async def undo(self, change_set_id: UUID) -> httpx2.Response:
        return await self.copy.jess.write(f"/api/activity/{change_set_id}/undo")

    async def rows(self, table: Any) -> list[Any]:  # noqa: ANN401
        async with self.copy.database.transaction(user_id=self.copy.user) as session:
            return list((await session.execute(select(table).order_by(table.id))).scalars())


class _Plan(LinkBlocks):
    """As planning will: the block's own row changes with its event."""

    async def apply(self, session: AsyncSession) -> Done[None]:
        done = await super().apply(session)
        for link in self.links:
            moved = text("UPDATE blocks SET on_date = on_date + 1 WHERE id = :id")
            await session.execute(moved, {"id": link.block_id})
        return done


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        desk = Desk(await Copy.connect(jess, database, user_id), "")
        yield desk


@pytest.fixture
async def ready(desk: Desk) -> Desk:
    desk.jess = (await desk.set_up())["calendar_id"]
    desk.google.writes.clear()
    return desk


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


async def test_a_set_is_written_marked_and_undone_as_one(ready: Desk) -> None:
    block, travel, item = new_event_id(), new_event_id(), uuid.uuid7()
    ready.google.events.put(ME, {"id": "yours", "etag": '"1"', "summary": "Dentist"})

    planned = await ready.write((block, content("Outline", item=item)), (travel, content("Bike", 8)), main=[travel])

    assert ready.says(ready.jess) == {block: "Outline"}
    assert ready.says(ME) == {"yours": "Dentist", travel: "Bike"}
    kept = ready.google.events.kept[ready.jess][block]
    assert kept["extendedProperties"] == {"private": {"jess_item": str(item)}}
    linked = {(row.google_calendar_id, row.google_event_id) for row in await ready.rows(PlannedBlock)}
    assert linked == {(ready.jess, block), (ME, travel)}

    # Moved, one deleted; then each change undone in its turn, the last first
    changed = await ready.write((block, content("Outline, part 2", 14, item)), (travel, None), main=[travel])
    assert (ready.says(ready.jess), ready.says(ME)) == ({block: "Outline, part 2"}, {"yours": "Dentist"})
    assert (await ready.undo(changed)).status_code == 200
    assert (ready.says(ready.jess), ready.says(ME)) == ({block: "Outline"}, {"yours": "Dentist", travel: "Bike"})
    assert ready.google.events.kept[ready.jess][block]["start"] == kept["start"]
    assert (await ready.undo(planned)).status_code == 200
    assert (ready.says(ready.jess), ready.says(ME)) == ({}, {"yours": "Dentist"})
    assert {row.google_event_id for row in await ready.rows(PlannedBlock)} == {None}
    assert (await ready.undo(planned)).json()["error"] == "already_undone"


async def test_an_event_changed_since_it_was_read_is_neither_changed_nor_deleted(ready: Desk) -> None:
    first, second = new_event_id(), new_event_id()
    await ready.write((first, content("Outline")), (second, content("Review", 11)))
    stale = ready.google.events.kept[ready.jess][second]["etag"]
    ready.google.edit(ready.jess, second, summary="Review with Sam")
    ready.google.writes.clear()

    for to in (content("Later", 15), None):
        with pytest.raises(CalendarWriteFailedError) as failed:
            await _with_etag(ready, second, to, stale)
        assert (failed.value.reason, failed.value.left) == (Reason.CHANGED, ())
    assert ready.google.writes == []

    # Changed between the reading and the write: Google's own check, or the broker's, stops it
    def meanwhile(number: int) -> None:
        if number == 1:
            ready.google.edit(ready.jess, second, summary="Mine now")

    ready.google.after = meanwhile
    with pytest.raises(CalendarWriteFailedError) as failed:
        await ready.write((first, content("Moved", 16)), (second, None))
    assert failed.value.reason is Reason.CHANGED
    assert ready.says(ready.jess) == {first: "Outline", second: "Mine now"}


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
    timed = ready.google.events.kept[ready.jess][event_id]["start"]
    day = NOW.date() + timedelta(days=7)

    moved = await ready.write(
        (event_id, EventContent(item_id=item, title="Outline", starts_on=day, ends_on=day + timedelta(days=1)))
    )

    assert ready.google.events.kept[ready.jess][event_id]["start"] == {"date": day.isoformat()}
    assert (await ready.undo(moved)).status_code == 200
    assert ready.google.events.kept[ready.jess][event_id]["start"] == timed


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
