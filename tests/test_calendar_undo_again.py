"""
An undo tried again after a set of calendar writes failed and was taken back (tech §2.7, §3.6).

Taking a set back gives its events new versions, which are Jess's own: only someone else's change refuses the undo.
"""

import asyncio
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor
from jess.commands.calendars import journal
from jess.commands.calendars.settling import settle
from jess.commands.calendars.undoing import undo_change_set
from jess.commands.calendars.writes import CalendarWriteFailedError, new_event_id
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.calendar_desk import Desk, calendar_desk, content


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with calendar_desk(settings, database, user_id, tmp_path) as desk:
        desk.jess = (await desk.set_up())["calendar_id"]
        yield desk


def _limit_the_second_write(desk: Desk) -> None:
    """Google refuses the next set's second write, so its first one is taken back."""
    desk.google.writes.clear()
    limited = httpx2.Response(403, json={"error": {"errors": [{"reason": "rateLimitExceeded"}]}})
    desk.google.before = lambda number: limited if number == 2 else None


async def _settle(desk: Desk, now: datetime) -> None:
    async with desk.copy.database.transaction(user_id=desk.copy.user) as session:
        await settle(session, desk.copy.jess.secrets, now)


@pytest.mark.parametrize("edited", [False, True], ids=["untouched", "edited"])
async def test_an_undo_that_failed_works_when_tried_again_unless_you_changed_an_event(
    desk: Desk, *, edited: bool
) -> None:
    first, second = new_event_id(), new_event_id()
    planned = await desk.write((first, content("Outline")), (second, content("Review", 11)))
    _limit_the_second_write(desk)
    failed = await desk.undo(planned)
    assert (failed.status_code, failed.json()["error"]) == (409, "calendar_write_failed")
    assert desk.says(desk.jess) == {first: "Outline", second: "Review"}

    if edited:
        # The last one is put back first: this is the event that was taken back
        desk.google.edit(desk.jess, second, colorId="5")
    again = await desk.undo(planned)

    if edited:
        assert (again.status_code, again.json()["error"]) == (409, "changed_since")
        assert desk.says(desk.jess) == {first: "Outline", second: "Review"}
    else:
        assert again.status_code == 200, again.text
        assert desk.says(desk.jess) == {}


async def test_a_change_can_be_undone_after_a_later_one_failed(desk: Desk) -> None:
    first, second = new_event_id(), new_event_id()
    planned = await desk.write((first, content("Outline")), (second, content("Review", 11)))
    _limit_the_second_write(desk)
    with pytest.raises(CalendarWriteFailedError):
        await desk.write((first, content("Moved", 15)), (second, None))

    assert (await desk.undo(planned)).status_code == 200
    assert desk.says(desk.jess) == {}


async def test_a_change_can_be_undone_after_a_later_one_was_cut_short_and_settled(desk: Desk) -> None:
    event_id = new_event_id()
    planned = await desk.write((event_id, content("Outline")))

    class Stopped(BaseException):
        """The process ends: nothing of Jess's runs any more."""

    def stop(_: int) -> None:
        raise Stopped

    desk.google.after = stop
    with pytest.raises(BaseException) as stopped:  # noqa: PT011 - anyio may group it
        await desk.write((event_id, content("Moved", 15)))
    assert not isinstance(stopped.value, Exception)
    desk.google.after = lambda _: None
    await _settle(desk, NOW + timedelta(minutes=6))
    assert desk.says(desk.jess) == {event_id: "Outline"}

    assert (await desk.undo(planned)).status_code == 200
    assert desk.says(desk.jess) == {}


async def test_an_undo_tried_again_before_the_failed_one_is_settled_stays(desk: Desk) -> None:
    first, second = new_event_id(), new_event_id()
    planned = await desk.write((first, content("Outline")), (second, content("Review", 11)))
    _limit_the_second_write(desk)
    unreachable = desk.copy.jess.google.unreachable

    def lose_sight(number: int) -> None:
        if number == 3:
            unreachable.add(desk.jess)

    # The third write takes the first one back: Google answers it, then no longer lets the event be read
    desk.google.after = lose_sight
    failed = await desk.undo(planned)
    assert [left["why"] for left in failed.json()["left"]] == ["unknown"]
    unreachable.clear()

    assert (await desk.undo(planned)).status_code == 200
    await _settle(desk, datetime.now(UTC) + timedelta(minutes=10))
    assert desk.says(desk.jess) == {}


async def test_an_undo_that_fails_at_its_very_end_never_waits_for_its_own_rows(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    event_id = new_event_id()
    planned = await desk.write((event_id, content("Outline")))
    close_done = journal.close_done

    async def then_fail(
        session: AsyncSession, change_set_id: UUID, etags: Mapping[UUID, str | None], now: datetime
    ) -> None:
        await close_done(session, change_set_id, etags, now)
        raise RuntimeError

    # The journal's rows are written, so locked, by the undo's transaction when the one beside it writes them too
    monkeypatch.setattr(journal, "close_done", then_fail)
    with pytest.raises(RuntimeError):
        async with asyncio.timeout(10), desk.copy.database.transaction(user_id=desk.copy.user) as session:
            await undo_change_set(session, desk.copy.jess.secrets, planned, actor=Actor.YOU, now=NOW)
    monkeypatch.undo()

    assert desk.says(desk.jess) == {event_id: "Outline"}
    assert (await desk.undo(planned)).status_code == 200
