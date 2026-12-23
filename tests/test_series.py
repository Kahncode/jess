"""Repeating items (features §3, tech §3.2, D55, D56): occurrences created, ticked, missed, moved and skipped."""

from datetime import UTC, date, datetime, time
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute, undo
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import Complete
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.commands.series import clock
from jess.commands.series.commands import AfterDone, OnSchedule, SetRepeat
from jess.commands.series.engine import IfMissed, NoTimeZoneError, ZoneMode
from jess.commands.series.occurrences import MoveOccurrence, SkipOccurrence
from jess.commands.series.rules import Unit
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.series_models import Occurrence
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from tests.conftest import write_headers
from tests.items import run


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2027, 1, 4, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """The series' clock, which the test sets."""
    fixed = Clock()
    monkeypatch.setattr(clock, "now", fixed)
    return fixed


async def repeating(session: AsyncSession, title: str, repeat: OnSchedule | AfterDone) -> UUID:
    """An item of yours repeating, in Paris, your home zone."""
    await run(session, ChangeSettings(home_time_zone="Europe/Paris"))
    item_id = (await example_item(session, title)).id
    await run(session, SetRepeat(item_id=item_id, repeat=repeat))
    return item_id


async def occurrences(session: AsyncSession, item_id: UUID) -> dict[date, str]:
    query = text(
        "SELECT o.scheduled_on, o.status FROM occurrences o JOIN series s ON s.id = o.series_id"
        " WHERE s.item_id = :item ORDER BY o.scheduled_on"
    )
    return dict((await session.execute(query, {"item": item_id})).all())


async def test_a_schedule_keeps_its_dates_when_done_late_and_an_interval_counts_from_the_day_done(
    database: Database, user_id: UUID, now: Clock
) -> None:
    now.at = datetime(2026, 12, 1, 12, tzinfo=UTC)
    async with database.transaction(user_id=user_id) as session:
        every_2_years = OnSchedule(rule="FREQ=YEARLY;INTERVAL=2", starts_on=date(2024, 12, 14))
        inspection = await repeating(session, "Car inspection", every_2_years)
        oil = await repeating(
            session, "Oil change", AfterDone(every=12, unit=Unit.MONTHS, last_done_on=date(2025, 7, 5))
        )
        assert await occurrences(session, inspection) == {date(2026, 12, 14): "open"}
        assert await occurrences(session, oil) == {date(2026, 7, 5): "open"}

        now.at = datetime(2027, 3, 14, 12, tzinfo=UTC)  # 3 months after the inspection was due
        await run(session, Complete(item_id=inspection))
        now.at = datetime(2026, 10, 5, 12, tzinfo=UTC)  # 3 months after the oil change was due
        ticked = await run(session, Complete(item_id=oil))

        assert await occurrences(session, inspection) == {date(2026, 12, 14): "done", date(2028, 12, 14): "open"}
        assert await occurrences(session, oil) == {date(2026, 7, 5): "done", date(2027, 10, 5): "open"}
        assert ticked.status == "not_started"  # the item stays, with its next one


@pytest.mark.parametrize(
    ("if_missed", "first"), [(IfMissed.STILL_NEEDED, "open"), (IfMissed.SKIP, "missed")], ids=["still", "skip"]
)
async def test_a_missed_one_stays_open_unless_it_may_be_skipped_once_the_next_comes(  # noqa: PLR0913, PLR0917
    settings: JessSettings, database: Database, user_id: UUID, now: Clock, if_missed: IfMissed, first: str
) -> None:
    watering = OnSchedule(rule="FREQ=WEEKLY;BYDAY=SU", starts_on=date(2027, 1, 3), at=time(10), if_missed=if_missed)
    async with database.transaction(user_id=user_id) as session:
        item_id = await repeating(session, "Water the plants", watering)
    # Sunday 17/01, after 10:00 in Paris: the wakes of 10/01 and 17/01 are due, and run as the worker runs them
    now.at = datetime(2027, 1, 17, 9, 30, tzinfo=UTC)
    async with database.transaction(user_id=user_id) as session:
        assert await claim_due_wakes(session, now.at, Restart.of(WorkerSettings(), up_since=now.at)) == 2
    await run_worker(settings, wait=False, install_signal_handlers=False)

    async with database.transaction(user_id=user_id) as session:
        found = await occurrences(session, item_id)
    assert (found[date(2027, 1, 10)], found[date(2027, 1, 17)]) == (first, "open")
    assert max(found) == date(2027, 2, 14)  # 4 weeks ahead of the pass


async def _rows(session: AsyncSession) -> dict[UUID, dict[str, Any]]:
    found = await session.scalars(select(Occurrence).execution_options(populate_existing=True))
    names = [column.name for column in Occurrence.__table__.columns]
    return {row.id: {name: getattr(row, name) for name in names} for row in found}


async def _wake(session: AsyncSession, occurrence_id: UUID) -> datetime | None:
    query = text("SELECT due_at FROM wakes WHERE occurrence_id = :id")
    return (await session.execute(query, {"id": occurrence_id})).scalar_one_or_none()


@pytest.mark.usefixtures("now")
@pytest.mark.parametrize("action", ["move", "skip"])
async def test_moving_or_skipping_one_changes_no_other_and_moves_its_wake(
    database: Database,
    user_id: UUID,
    action: str,
) -> None:
    async with database.transaction(user_id=user_id) as session:
        watering = OnSchedule(rule="FREQ=WEEKLY;BYDAY=SU", starts_on=date(2027, 1, 3), at=time(10))
        await repeating(session, "Water the plants", watering)
        before = await _rows(session)
        target = min(before, key=lambda key: before[key]["due_at"])
        command = (
            MoveOccurrence(occurrence_id=target, due_on=date(2027, 1, 9), due_time=time(18))
            if action == "move"
            else SkipOccurrence(occurrence_id=target)
        )
        done = await execute(session, command, actor=Actor.YOU)
        after = await _rows(session)

        assert {key: row for key, row in after.items() if key != target} == {
            key: row for key, row in before.items() if key != target
        }
        moved = datetime(2027, 1, 9, 17, tzinfo=UTC) if action == "move" else None
        assert await _wake(session, target) == moved

        assert done.change_set_id is not None
        await undo(session, done.change_set_id, actor=Actor.YOU)
        assert await _wake(session, target) == before[target]["due_at"]


async def test_follows_me_without_a_known_zone_is_refused(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        item_id = (await example_item(session, "Water the plants")).id
        repeat = OnSchedule(rule="FREQ=WEEKLY", starts_on=date(2027, 1, 3), zone_mode=ZoneMode.FOLLOWS_ME)
        with pytest.raises(NoTimeZoneError):
            await run(session, SetRepeat(item_id=item_id, repeat=repeat))


@pytest.mark.usefixtures("now")
async def test_the_lists_show_a_repeating_items_oldest_open_occurrence(api: AsyncClient) -> None:
    space = await api.post("/api/spaces", json={"name": "Home"}, headers=write_headers())
    body = {"title": "Pay the rent", "space_id": space.json()["value"]["id"]}
    created = await api.post("/api/items", json=body, headers=write_headers())
    item_id = created.json()["value"]["id"]
    repeat = {
        "kind": "schedule",
        "rule": "FREQ=MONTHLY;BYMONTHDAY=31",
        "starts_on": "2027-01-01",
        "zone_mode": "fixed",
        "time_zone": "Europe/Paris",
    }
    set_repeat = await api.put(f"/api/items/{item_id}/repeat", json={"repeat": repeat}, headers=write_headers())
    assert set_repeat.status_code == 200, set_repeat.text

    listed = (await api.get("/api/items")).json()["items"]
    assert [entry["occurrence"]["due_on"] for entry in listed if entry["id"] == item_id] == ["2027-01-31"]
