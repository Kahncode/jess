"""
The copy of the calendars (tech §2.3, D68): kept current with sync tokens, whole each night, and whose words it holds.

Jess's API and the real `secrets` service, with a fake Google beyond it.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.calendars.polling import poll_account, queue_due
from jess.commands.calendars.syncing import wait_for_syncs
from jess.db.connection_models import ConnectionRead
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.calendar_copy import CALENDARS, FAMILY, NOW, SAM, Copy
from tests.conftest import ScratchDatabase
from tests.connected_jess import connected_jess
from tests.fake_calendar import ME, event


@pytest.fixture
async def copy(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Copy]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield await Copy.connect(jess, database, user_id)


def rows(database: ScratchDatabase) -> dict[str, tuple]:
    """Each event's row, with the transaction that wrote it last."""
    query = (
        "SELECT external_id, xmin::text, id, title, starts_at, starts_on, untrusted FROM calendar_events"
        " ORDER BY external_id"
    )
    with database.owner_connection() as owner:
        return {row[0]: row[1:] for row in owner.execute(query)}


async def test_changes_arrive_through_the_token_and_a_whole_read_gives_the_same_copy(
    copy: Copy, migrated_database: ScratchDatabase
) -> None:
    events = copy.jess.google.events
    weekly = {"recurringEventId": "weekly", "iCalUID": "weekly@google.com"}
    events.put(
        ME,
        event("Kept", "2027-01-04T09:00:00+01:00", "2027-01-04T10:00:00+01:00"),
        event("Changed", "2027-01-05", "2027-01-06"),
        event("Moved", "2027-01-06T09:00:00Z", "2027-01-06T10:00:00Z"),
        event("Deleted", "2027-01-07T09:00:00Z", "2027-01-07T10:00:00Z"),
        event("Left", "2027-01-08T09:00:00Z", "2027-01-08T10:00:00Z"),
        event("weekly_1", "2027-01-11T09:00:00Z", "2027-01-11T10:00:00Z", **weekly),
        event("weekly_2", "2027-01-18T09:00:00Z", "2027-01-18T10:00:00Z", **weekly),
    )
    assert await copy.sync() == []
    first = rows(migrated_database)
    assert len(first) == 7

    events.put(
        ME,
        event("Changed", "2027-01-05", "2027-01-06", summary="Renamed"),
        event("Moved", "2027-01-09T09:00:00Z", "2027-01-09T10:00:00Z"),
        event("Left", "2029-01-08T09:00:00Z", "2029-01-08T10:00:00Z"),
        event("Added", "2027-01-10T09:00:00Z", "2027-01-10T10:00:00Z"),
    )
    events.delete(ME, "Deleted")
    events.delete(ME, "weekly")
    events.reads.clear()
    assert await copy.sync(NOW + timedelta(minutes=2)) == []

    assert [token is not None for _, token in events.reads] == [True] * len(CALENDARS)
    assert await copy.titles() == ["Kept", "Renamed", "Moved", "Added"]
    changed = rows(migrated_database)
    assert changed["Kept"] == first["Kept"]
    assert changed["Moved"][1] == first["Moved"][1]

    # Google refuses every token: a whole read finds the same, and writes nothing
    events.forget_tokens()
    events.reads.clear()
    assert await copy.sync(NOW + timedelta(minutes=4)) == []
    assert events.reads == [(calendar, None) for calendar in CALENDARS]
    assert rows(migrated_database) == changed


async def test_the_nightly_read_drops_what_left_the_range_and_adds_what_entered_it(copy: Copy) -> None:
    events = copy.jess.google.events
    events.put(
        ME,
        event("Long ago", "2026-11-26T09:00:00Z", "2026-11-26T10:00:00Z"),
        event("Soon", "2027-01-04T09:00:00Z", "2027-01-04T10:00:00Z"),
        event("In a year", "2028-01-10T09:00:00Z", "2028-01-10T10:00:00Z"),
    )
    await copy.sync()
    before, in_a_year = NOW - timedelta(days=30), NOW + timedelta(days=360)
    assert (await copy.titles(before), await copy.titles(in_a_year)) == (["Long ago", "Soon"], [])

    # 03:59 in Brussels, seven days later: not yet the night's read
    late = datetime(2027, 1, 14, 2, 59, tzinfo=UTC)
    await copy.sync(late - timedelta(days=1) + timedelta(minutes=1))
    events.reads.clear()
    await copy.sync(late)
    assert all(token for _, token in events.reads)
    events.reads.clear()
    await copy.sync(late + timedelta(minutes=1))

    assert events.reads == [(calendar, None) for calendar in CALENDARS]
    assert (await copy.titles(before), await copy.titles(in_a_year)) == (["Soon"], ["In a year"])


async def test_an_ended_sign_in_keeps_every_row_and_a_new_one_goes_on_from_the_token(
    copy: Copy, migrated_database: ScratchDatabase
) -> None:
    google = copy.jess.google
    google.events.put(ME, *(event(name, "2027-01-04", "2027-01-05") for name in ("One", "Two", "Three")))
    await copy.sync()
    kept = rows(migrated_database)

    google.refresh_error = "invalid_grant"
    google.end_access()
    unread = await copy.sync(NOW + timedelta(minutes=2))

    assert [each.problem for each in unread] == ["sign_in_ended"] * len(CALENDARS)
    assert rows(migrated_database) == kept
    health = (await copy.period())["calendars"]
    assert {(each["problem"], each["last_read_at"]) for each in health} == {("sign_in_ended", "2026-12-24T10:00:00Z")}

    google.refresh_error = None
    google.events.put(ME, event("Four", "2027-01-04", "2027-01-05"))
    google.events.reads.clear()
    await copy.jess.sign_in(str(copy.account), "1001")
    assert await copy.sync(NOW + timedelta(minutes=4)) == []

    assert all(token for _, token in google.events.reads)
    now = rows(migrated_database)
    assert {name: now[name] for name in kept} == kept
    assert sorted(now) == ["Four", "One", "Three", "Two"]


async def test_an_event_someone_else_may_have_written_is_untrusted(copy: Copy) -> None:
    """Security (tech §1.3): trusted only when everything says you wrote it."""
    at = ("2027-01-04T09:00:00Z", "2027-01-04T10:00:00Z")
    other = {"email": "mallory@example.net"}
    copy.jess.google.events.put(
        ME,
        event("Yours", *at),
        event("Yours in capitals", *at, creator={"email": ME.upper()}),
        event("Invitation", *at, creator=other, organizer=other),
        event("Yours, run by another", *at, organizer=other),
        event("Written by another for you", *at, creator=other),
        event("Open to its guests", *at, guestsCanModify=True),
        event("From a mail", *at, eventType="fromGmail"),
        event("Of an unknown type", *at, eventType="somethingNew"),
        event("Without an author", *at, creator={}),
        event("Without an organizer", *at, organizer={}),
        # "You" there is whose calendar it is, and a property is no proof
        event("Says it is you", *at, creator=other | {"self": True}, organizer=other | {"self": True}),
        event("Says Jess made it", *at, creator=other, extendedProperties={"private": {"jess_item": "1"}}),
    )
    # A calendar others own: they may rewrite what you put there
    copy.jess.google.events.put(FAMILY, event("Yours, on another's calendar", *at))
    copy.jess.google.events.put(SAM, {**event("Busy", *at), "creator": {}, "organizer": {}, "summary": ""})
    await copy.sync()

    events = (await copy.period())["events"]

    assert len(events) == 14
    assert {each["title"] for each in events if not each["untrusted"]} == {"Yours", "Yours in capitals"}


async def test_one_calendar_or_account_that_fails_leaves_the_others_and_waits_as_told(
    copy: Copy, database: Database, user_id: UUID
) -> None:
    jess, events = copy.jess, copy.jess.google.events
    second = UUID(await jess.add())
    await jess.sign_in(str(second), "1002")
    events.put(ME, event("Before", "2027-01-04", "2027-01-05"))
    await copy.sync(NOW, copy.account, second)

    # One calendar: the others are read, at the usual pace
    events.refuses[SAM] = (404, {})
    events.put(ME, event("After", "2027-01-04", "2027-01-05"))
    later = NOW + timedelta(minutes=2)
    (unread,) = await copy.sync(later)
    assert (unread.calendar, unread.problem) == (SAM, "calendar_closed")
    assert await copy.titles() == ["Before", "Before", "After"]
    health = {(each["name"], each["problem"]) for each in (await copy.period())["calendars"] if each["problem"]}
    assert health == {(SAM, "calendar_closed")}
    events.refuses.clear()

    # One account asked to wait ten minutes, at its first calendar: nothing more is asked of Google meanwhile
    events.refuses[ME] = (429, {"Retry-After": "600"})
    assert {each.problem for each in await copy.sync(later)} == {"rate_limited"}
    asked = len(jess.google.requests)
    assert {each.problem for each in await copy.sync(later + timedelta(minutes=9))} == {"rate_limited"}
    assert len(jess.google.requests) == asked
    events.refuses.clear()
    async with database.transaction(user_id=user_id) as session:
        assert await queue_due(session, later + timedelta(minutes=9)) == [second]
    async with database.transaction(user_id=user_id) as session:
        await poll_account(session, jess.secrets, second, later + timedelta(minutes=9))
    assert await copy.titles() == ["Before", "Before", "After", "After"]
    async with database.transaction(user_id=user_id) as session:
        assert await queue_due(session, later + timedelta(minutes=10)) == [copy.account]
    assert await copy.sync(later + timedelta(minutes=10)) == []


async def test_a_read_skipped_while_the_account_is_written_to_stays_due(
    copy: Copy, database: Database, user_id: UUID
) -> None:
    copy.jess.google.writes.events.put(ME, event("Dentist", "2027-01-04", "2027-01-05"))
    now = datetime.now(UTC) + timedelta(seconds=1)
    async with database.transaction(user_id=user_id) as session:
        assert await queue_due(session, now) == [copy.account]
    async with database.transaction(user_id=user_id) as writing:
        await wait_for_syncs(writing, [copy.account])
        async with database.transaction(user_id=user_id) as session:
            await poll_account(session, copy.jess.secrets, copy.account, now)
    assert await copy.titles() == []
    async with database.transaction(user_id=user_id) as session:
        assert (await session.execute(select(ConnectionRead.next_read_at))).scalar_one() == now


async def test_the_worker_runs_the_queued_syncs_and_backs_off_while_the_vault_is_away(
    copy: Copy, database: Database, user_id: UUID, settings: JessSettings
) -> None:
    # The tests' worker has no `secrets` to call
    async with database.transaction(user_id=user_id) as session:
        now = datetime.now(UTC) + timedelta(seconds=1)
        assert await queue_due(session, now) == [copy.account]

    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert {each["problem"] for each in (await copy.period())["calendars"]} == {"unreachable"}
    async with database.transaction(user_id=user_id) as session:
        assert await queue_due(session, datetime.now(UTC) + timedelta(minutes=2)) == []
    async with database.transaction(user_id=user_id) as session:
        assert await queue_due(session, datetime.now(UTC) + timedelta(minutes=4)) == [copy.account]


async def test_open_screens_hear_of_changes_alone_and_activity_of_no_poll(
    copy: Copy, migrated_database: ScratchDatabase
) -> None:
    def heard() -> list[list[str]]:
        with migrated_database.owner_connection() as owner:
            return [tables for (tables,) in owner.execute("SELECT tables FROM events ORDER BY tx, id")]

    await copy.sync()
    await copy.jess.list()
    before, activity = heard(), (await copy.jess.api.get("/api/activity")).json()
    await copy.sync(NOW + timedelta(minutes=2))
    assert heard() == before

    copy.jess.google.events.put(ME, event("New", "2027-01-04", "2027-01-05"))
    await copy.sync(NOW + timedelta(minutes=4))

    assert heard() == [*before, ["calendar_events"]]
    assert (await copy.jess.api.get("/api/activity")).json() == activity
