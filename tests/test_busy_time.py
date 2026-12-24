"""Your busy time (tech §2.3): every calendar as times in your time zone, or a refusal that says why."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from jess.commands.calendars.busy import BusyRefused, BusyTime
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import FAMILY, HOLIDAYS, NOW, SAM, Copy
from tests.connected_jess import connected_jess
from tests.fake_calendar import ME, event

BRUSSELS = ZoneInfo("Europe/Brussels")


@pytest.fixture
async def copy(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Copy]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield await Copy.connect(jess, database, user_id)


def there(*when: int) -> datetime:
    return datetime(*when, tzinfo=BRUSSELS)  # pyright: ignore[reportArgumentType]


async def ranges(copy: Copy, starts_at: datetime, ends_at: datetime) -> list[tuple[datetime, datetime, bool]]:
    busy = await copy.busy(starts_at, ends_at)
    assert isinstance(busy, BusyTime), busy
    return [(each.starts_at, each.ends_at, each.out_of_office) for each in busy.ranges]


async def test_whole_days_absences_and_clock_changes_are_times_where_you_are(copy: Copy) -> None:
    away = {"eventType": "outOfOffice"}
    copy.jess.google.events.put(
        ME,
        # The clocks go forward on the first, back on the second: 23 and 25 hours
        event("Short day", "2027-03-28", "2027-03-29"),
        event("Long day", "2027-10-31", "2027-11-01"),
        event("Over the change", "2027-03-27T23:00:00+01:00", "2027-03-28T04:00:00+02:00"),
        event("Three days", "2027-06-01", "2027-06-04"),
        event("Away", "2027-07-01T00:00:00+02:00", "2027-07-05T00:00:00+02:00", **away),
    )
    # Someone else's absence, on a calendar shared with you
    copy.jess.google.events.put(SAM, event("Sam away", "2027-07-06T00:00:00Z", "2027-07-07T00:00:00Z", **away))

    found = await ranges(copy, there(2027, 1, 1), there(2027, 12, 1))

    assert found == [
        (there(2027, 3, 27, 23), there(2027, 3, 28, 4), False),
        (there(2027, 3, 28), there(2027, 3, 29), False),
        (there(2027, 6, 1), there(2027, 6, 4), False),
        (there(2027, 7, 1), there(2027, 7, 5), True),
        (datetime(2027, 7, 6, tzinfo=UTC), datetime(2027, 7, 7, tzinfo=UTC), False),
        (there(2027, 10, 31), there(2027, 11, 1), False),
    ]
    hours = [(end.astimezone(UTC) - start.astimezone(UTC)) / timedelta(hours=1) for start, end, _ in found]
    assert (hours[0], hours[1], hours[5]) == (4, 23, 25)
    # A day in the middle of one, by its edges: the day after the last isn't in it
    assert len(await ranges(copy, there(2027, 6, 3, 23), there(2027, 6, 4))) == 1
    assert await ranges(copy, there(2027, 6, 4), there(2027, 6, 5)) == []


async def test_what_takes_no_time_is_left_out_and_one_meeting_counts_once(copy: Copy) -> None:
    def at(name: str, hour: int, **more: object) -> dict:
        return event(name, f"2027-01-04T{hour:02}:00:00+01:00", f"2027-01-04T{hour + 1:02}:00:00+01:00", **more)

    declined, waiting = ([{"self": True, "responseStatus": each}] for each in ("declined", "needsAction"))
    same = {"iCalUID": "shared@google.com"}
    copy.jess.google.events.put(
        ME,
        at("Free", 8, transparency="transparent"),
        at("Declined", 9, attendees=declined),
        at("Not answered", 10, attendees=waiting),
        at("Maybe", 11, status="tentative"),
        at("Shared", 12, **same),
        at("Declined here", 13, attendees=declined, iCalUID="twice@google.com"),
        event("No length", "2027-01-04T15:00:00+01:00", "2027-01-04T15:00:00+01:00"),
    )
    copy.jess.google.events.put(
        FAMILY,
        at("Shared too", 12, **same),
        # Another date of the same series is another meeting
        at("Next one", 14, **same),
        at("Accepted here", 13, iCalUID="twice@google.com"),
    )

    busy = await copy.busy(there(2027, 1, 4), there(2027, 1, 5))

    assert isinstance(busy, BusyTime)
    assert [(each.starts_at.astimezone(BRUSSELS).hour, len(each.event_ids)) for each in busy.ranges] == [
        (10, 1),
        (11, 1),
        (12, 2),
        (13, 1),
        (14, 1),
    ]


async def test_busy_time_is_refused_unless_every_calendar_was_just_read(copy: Copy) -> None:
    google = copy.jess.google
    google.events.put(ME, event("Known", "2027-01-04", "2027-01-05"))
    day = (there(2027, 1, 4), there(2027, 1, 5))
    assert len(await ranges(copy, *day)) == 1

    google.events.refuses[HOLIDAYS] = (503, {})
    refused = await copy.busy(*day)
    assert isinstance(refused, BusyRefused)
    (unread,) = refused.unread
    assert (unread.account, unread.calendar, unread.problem) == (ME, "Holidays in Belgium", "unreachable")

    # The whole account, then nothing to read it with
    google.events.refuses.clear()
    google.calendars = "unavailable"
    refused = await copy.busy(*day)
    assert isinstance(refused, BusyRefused)
    assert [each.problem for each in refused.unread] == ["unreachable"] * 4
    google.calendars = None

    # It syncs first: what you just changed counts
    google.events.delete(ME, "Known")
    assert await ranges(copy, *day) == []

    # Past what the copy covers, nobody knows
    for period in ((NOW, NOW + timedelta(days=400)), (NOW - timedelta(days=40), NOW)):
        refused = await copy.busy(*period)
        assert isinstance(refused, BusyRefused)
        assert refused.covers is not None
        assert refused.covers.starts_at <= NOW - timedelta(days=30)
        assert refused.covers.ends_at >= NOW + timedelta(days=366)
