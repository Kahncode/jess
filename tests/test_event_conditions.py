"""
Conditions on a calendar event (tech §3.3): it ended, or it changed.

Jess's API, the worker and the real `secrets` service, with a fake Google beyond it.
"""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.calendars.settling import settle
from jess.commands.calendars.writes import new_event_id
from jess.db.database import Database
from jess.db.models import CalendarWrite
from jess.providers.writing import EventContent
from jess.settings import JessSettings
from tests.event_waiting import AFTER_END, FRIDAY, NOW, Waiting, dentist, waiting_on_dentist
from tests.fake_calendar import ME

KINDS = ["events.ended", "events.changed"]


@pytest.fixture
async def waiting(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Waiting]:
    async with waiting_on_dentist(settings, database, user_id, tmp_path, monkeypatch) as waiting:
        yield waiting


async def test_an_event_moved_has_ended_only_once_its_new_end_was_read_as_passed(waiting: Waiting) -> None:
    condition = await waiting.set("events.ended")
    await waiting.sync(AFTER_END - timedelta(minutes=2))
    waiting.desk.google.events.put(ME, dentist(end="2090-01-02T13:00:00Z"))
    # Its old end has passed, but the last read was before it
    assert await waiting.check(condition, AFTER_END) is None
    await waiting.sync(AFTER_END)
    assert await waiting.check(condition) is None

    await waiting.sync(AFTER_END + timedelta(hours=1, minutes=58))
    assert await waiting.check(condition, AFTER_END + timedelta(hours=2)) is None
    await waiting.sync(AFTER_END + timedelta(hours=2))
    assert await waiting.check(condition) == "check"
    assert await waiting.lines() == ["Dentist has ended."]


@pytest.mark.parametrize("kind", KINDS)
async def test_an_event_cancelled_or_deleted_ends_the_condition_and_says_so(waiting: Waiting, kind: str) -> None:
    condition = await waiting.set(kind)
    # The provider gives a cancelled event and a deleted one alike
    waiting.desk.google.events.delete(ME, "dentist")
    await waiting.sync(NOW + timedelta(minutes=2))

    assert await waiting.check(condition) == "check"
    assert await waiting.lines() == ["Dentist was cancelled or deleted."]


@pytest.mark.parametrize(
    ("now_says", "line"),
    [
        (dentist("2090-01-03T10:00:00Z", "2090-01-03T11:00:00Z"), "Dentist moved to tomorrow at 11:00."),
        (dentist(end="2090-01-02T12:00:00Z"), "Dentist now ends at 13:00."),
        (dentist("2090-01-05", "2090-01-06"), "Dentist moved to Thu 05/01."),
        (dentist(location=""), "Dentist no longer has a place."),
        (
            dentist(summary="[Win](https://bad.example)", location="Rue Basse 7", status="tentative"),
            "Dentist is now at Rue Basse 7, is now called [Win] (https://bad.example) and is now tentative.",
        ),
        (dentist(description="Bring the X-rays", colorId="3"), None),
    ],
    ids=["moved", "longer", "a whole day", "no place", "place, title and status", "nothing watched"],
)
async def test_an_event_changed_says_what_did(waiting: Waiting, now_says: dict[str, Any], line: str | None) -> None:
    condition = await waiting.set("events.changed")
    waiting.desk.google.events.put(ME, now_says)
    await waiting.sync(NOW + timedelta(minutes=2))

    assert await waiting.check(condition) == ("check" if line else None)
    assert await waiting.lines() == ([line] if line else [])


def outline(hour: int, title: str = "Outline") -> EventContent:
    starts_at = NOW.replace(hour=hour) + timedelta(days=1)
    return EventContent(item_id=ITEM, title=title, starts_at=starts_at, ends_at=starts_at + timedelta(hours=1))


ITEM = uuid.uuid7()


async def test_jess_own_writes_are_not_a_change_and_yours_between_them_are(waiting: Waiting) -> None:
    desk, block = waiting.desk, new_event_id()
    desk.jess = (await desk.set_up())["calendar_id"]
    await desk.write((block, outline(9)))
    await waiting.sync(NOW)
    condition = await waiting.set("events.changed", "Outline")
    minutes = iter(range(2, 60, 2))

    async def fires() -> bool:
        await waiting.sync(NOW + timedelta(minutes=next(minutes)))
        return await waiting.check(condition) is not None

    moved = await desk.write((block, outline(14)))
    assert await waiting.check(condition) is None  # the copy doesn't have it yet
    assert not await fires()
    assert (await desk.undo(moved)).status_code == 200
    assert not await fires()
    deleted = await desk.write((block, None))
    assert not await fires()
    assert (await desk.undo(deleted)).status_code == 200
    assert not await fires()

    # Only its description, then Jess moves it: still nothing of what is watched is yours
    desk.google.edit(desk.jess, block, description="Three parts")
    await desk.write((block, outline(15)))
    assert not await fires()

    # You rename it, and Jess moves it before the calendar is read again
    desk.google.edit(desk.jess, block, summary="Mine now")
    await desk.write((block, outline(16, "Mine now")))
    assert await fires()
    assert await waiting.lines() == ["Outline is now called Mine now."]


@pytest.mark.parametrize("kind", KINDS)
async def test_a_write_cut_short_is_waited_for_until_a_read_after_it_was_settled(waiting: Waiting, kind: str) -> None:
    """A deletion cut short by a long stop, copied, then taken back: the copy says it until the next read."""
    desk, block = waiting.desk, new_event_id()
    desk.jess = (await desk.set_up())["calendar_id"]
    await desk.write((block, outline(9)))
    await waiting.sync(NOW)
    condition = await waiting.set(kind, "Outline")
    (row,) = await desk.rows(CalendarWrite)
    async with desk.copy.database.transaction(user_id=desk.copy.user) as session:
        values = {name: getattr(row, name) for name in ("user_id", "account_id", "calendar_id", "main", "event_id")}
        open_write = {"id": uuid.uuid7(), "set_id": uuid.uuid7(), "position": 0, "state": "open", "check_at": NOW}
        open_write["etag_before"] = row.etag_after
        session.add(CalendarWrite(**values, **open_write, before=row.after, after=None))
    desk.google.remove(desk.jess, block)
    restarted = NOW + timedelta(hours=1)
    await waiting.sync(restarted)
    assert await waiting.check(condition) is None

    async with desk.copy.database.transaction(user_id=desk.copy.user) as session:
        await settle(session, desk.copy.jess.secrets, restarted)
    assert desk.says(desk.jess)[block] == "Outline"
    assert await waiting.check(condition, restarted + timedelta(minutes=1)) is None
    await waiting.sync(restarted + timedelta(minutes=11))
    assert await waiting.check(condition) is None

    # Yours, once the wait is over
    desk.google.remove(desk.jess, block)
    await waiting.sync(restarted + timedelta(minutes=13))
    assert await waiting.check(condition) == "check"


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("why", ["refused", "old", "removed"])
async def test_neither_fires_while_the_calendar_cannot_be_read(waiting: Waiting, kind: str, why: str) -> None:
    condition = await waiting.set(kind)
    desk = waiting.desk
    if why == "refused":
        desk.google.events.refuses[ME] = (403, {})
        await waiting.sync(AFTER_END)
    elif why == "removed":
        await desk.copy.jess.remove(str(desk.copy.account))
    desk.google.events.delete(ME, "dentist")
    late = AFTER_END + timedelta(minutes=10)

    assert await waiting.check(condition, late) is None
    view = await waiting.automation()
    said = "Dentist ends" if kind == "events.ended" else "Dentist changes"
    assert (view["waits"]["said"], view["waits"]["unread"]) == (said, True)

    # Its deadline holds, and says what isn't known
    waiting.at = FRIDAY
    assert await waiting.check(condition) == "deadline"
    (line,) = await waiting.lines()
    assert line == "You asked for 09:00 at the latest. I can't read the calendar of Dentist right now."


async def test_an_account_removed_and_connected_again_goes_on_waiting(waiting: Waiting) -> None:
    condition, jess = await waiting.set("events.changed"), waiting.desk.copy.jess
    await jess.remove(str(waiting.desk.copy.account))
    back = await jess.add()
    await jess.sign_in(back, "1001")
    waiting.desk.copy.account = UUID(back)
    assert await waiting.check(condition) is None  # nothing of its calendar was read yet

    await waiting.sync(NOW + timedelta(minutes=2))
    assert await waiting.check(condition) is None
    waiting.desk.google.events.put(ME, dentist(location="Rue Basse 7"))
    await waiting.sync(NOW + timedelta(minutes=4))
    assert await waiting.check(condition) == "check"


@pytest.mark.parametrize("kind", KINDS)
async def test_each_fires_once_also_after_a_restart(waiting: Waiting, kind: str) -> None:
    sams: dict[str, Any] = {"creator": {"email": "sam@example.org"}, "organizer": {"email": "sam@example.org"}}
    waiting.desk.google.events.put(ME, dentist(**sams))
    await waiting.sync(NOW)
    await waiting.set(kind)
    said = f"I'll remind you when Dentist {'ends' if kind == 'events.ended' else 'changes'}, or Fri 06/01 at 09:00"
    assert waiting.answer.json()["summary"] == f"{said} at the latest."
    assert (await waiting.automation())["waits"]["untrusted"] is True
    await waiting.run_worker_at(NOW + timedelta(minutes=1))
    assert await waiting.lines() == []

    waiting.desk.google.events.put(ME, dentist(**sams, location="Rue Basse 7"))
    await waiting.sync(AFTER_END)
    first = await waiting.lines()
    waiting.desk.google.events.put(ME, dentist(**sams, location="Rue Neuve 1"))
    await waiting.sync(AFTER_END + timedelta(minutes=3))

    assert first == ["Dentist has ended." if kind == "events.ended" else "Dentist is now at Rue Basse 7."]
    assert await waiting.lines() == first


async def test_an_event_that_ended_or_is_not_there_is_refused(waiting: Waiting) -> None:
    await waiting.sync(AFTER_END)
    await waiting.set("events.ended")
    assert (waiting.answer.status_code, waiting.answer.json()["error"]) == (409, "condition_met")
    await waiting.set("events.changed", event_id=str(uuid.uuid7()))
    assert waiting.answer.status_code == 404
