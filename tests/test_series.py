"""Repeating items (features §3, tech §3.2, D55, D56): occurrences created, ticked, missed, moved and skipped."""

from datetime import UTC, date, datetime, time, timedelta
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
from jess.commands.series.commands import AfterDone, OnSchedule, SetRepeat, times_ahead
from jess.commands.series.engine import IfMissed, NoTimeZoneError, ZoneMode
from jess.commands.series.occurrences import AdvanceSeries, MoveOccurrence, SkipOccurrence
from jess.commands.series.rules import Unit
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.series_models import Occurrence, Series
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
    watering = OnSchedule(
        rule="FREQ=WEEKLY;BYDAY=SU", starts_on=date(2027, 1, 3), times=[time(10)], if_missed=if_missed
    )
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
        watering = OnSchedule(rule="FREQ=WEEKLY;BYDAY=SU", starts_on=date(2027, 1, 3), times=[time(10)])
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


@pytest.mark.parametrize(
    ("rule", "starts_on", "times", "said"),
    [
        # Sunday 28/03/2027, 03:10 in Paris: the clocks went from 02:00 to 03:00, so 02:30 is 03:30, still to come
        ("FREQ=DAILY", date(2027, 3, 1), ["02:30:00"], ["2027-03-28 02:30:00", "2027-03-29 02:30:00"]),
        ("FREQ=DAILY", date(2027, 3, 1), ["03:00:00"], ["2027-03-29 03:00:00", "2027-03-30 03:00:00"]),
        (
            "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
            date(2027, 3, 26),
            ["18:00:00"],
            ["2027-03-29 18:00:00", "2027-03-30 18:00:00"],
        ),
        # Typed in any order, and twice
        (
            "FREQ=DAILY",
            date(2027, 3, 1),
            ["20:00:00", "03:00:00", "20:00:00"],
            ["2027-03-28 20:00:00", "2027-03-29 03:00:00"],
        ),
        ("FREQ=MONTHLY;BYMONTHDAY=-1", date(2027, 1, 1), [], ["2027-03-31", "2027-04-30"]),
        ("FREQ=MONTHLY;BYMONTHDAY=30,31", date(2028, 2, 1), [], ["2028-02-29", "2028-03-30"]),
        ("FREQ=YEARLY;BYMONTH=3,9;BYDAY=1MO", date(2027, 3, 2), [], ["2027-09-06", "2028-03-06"]),
        ("FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH;COUNT=3", date(2027, 3, 16), [], ["2027-03-30"]),
        ("FREQ=WEEKLY;UNTIL=20270320", date(2027, 3, 1), [], []),
    ],
)
async def test_the_times_said_back_are_those_then_created(  # noqa: PLR0913, PLR0917
    api: AsyncClient, now: Clock, rule: str, starts_on: date, times: list[str], said: list[str]
) -> None:
    now.at = datetime(2027, 3, 28, 1, 10, tzinfo=UTC)
    space = await api.post("/api/spaces", json={"name": "Home"}, headers=write_headers())
    body = {"title": "Pay the rent", "space_id": space.json()["value"]["id"]}
    item_id = (await api.post("/api/items", json=body, headers=write_headers())).json()["value"]["id"]
    zone = {"zone_mode": "fixed", "time_zone": "Europe/Paris"}
    schedule = {"rule": rule, "starts_on": starts_on.isoformat(), "times": times, **zone}

    def written(day: str, at: str | None) -> str:
        return f"{day} {at}" if at else day

    async def ahead() -> list[str]:
        answer = await api.get(f"/api/items/{item_id}/repeat/times", params=schedule)
        assert answer.status_code == 200, answer.text
        return [written(each["on"], each["at"]) for each in answer.json()]

    assert await ahead() == said
    repeat = {"kind": "schedule", **schedule}
    done = await api.put(f"/api/items/{item_id}/repeat", json={"repeat": repeat}, headers=write_headers())
    created = [written(o["due_on"], o["due_time"]) for o in done.json()["value"]["occurrences"]]
    # A date far ahead is created once the one before it came
    assert created[:2] == said[: len(created)]
    assert len(created) >= min(len(said), 1)
    # The same once it repeats so, and the form is opened again
    assert await ahead() == said


async def of_day(session: AsyncSession, item_id: UUID, day: date) -> list[tuple[time | None, str]]:
    """The day's occurrences by the time they are due at, in order."""
    query = (
        select(Occurrence.due_time, Occurrence.status)
        .join(Series, Series.id == Occurrence.series_id)
        .where(Series.item_id == item_id, Occurrence.due_on == day)
        .order_by(Occurrence.due_at, Occurrence.id)
    )
    return [(at, status) for at, status in await session.execute(query)]


MORNING, EVENING = time(8), time(20)
MONDAY, TUESDAY = date(2027, 1, 4), date(2027, 1, 5)
TWICE = OnSchedule(rule="FREQ=DAILY", starts_on=MONDAY, times=[MORNING, EVENING])


async def test_two_times_of_one_day_are_done_moved_and_skipped_apart_with_undo(
    database: Database, user_id: UUID, now: Clock
) -> None:
    now.at = datetime(2027, 1, 4, 6, tzinfo=UTC)
    async with database.transaction(user_id=user_id) as session:
        item_id = await repeating(session, "Take the pills", TWICE)
        rows = await _rows(session)
        ids = {(row["scheduled_on"], row["scheduled_time"]): key for key, row in rows.items()}
        for command, left in (
            (Complete(item_id=item_id), [(MORNING, "done"), (EVENING, "open")]),
            (SkipOccurrence(occurrence_id=ids[MONDAY, EVENING]), [(MORNING, "open"), (EVENING, "skipped")]),
            (
                MoveOccurrence(occurrence_id=ids[MONDAY, MORNING], due_on=MONDAY, due_time=time(22)),
                [(EVENING, "open"), (time(22), "open")],
            ),
        ):
            done = await execute(session, command, actor=Actor.YOU)
            assert await of_day(session, item_id, MONDAY) == left
            assert await of_day(session, item_id, TUESDAY) == [(MORNING, "open"), (EVENING, "open")]
            assert done.change_set_id is not None
            await undo(session, done.change_set_id, actor=Actor.YOU)
            assert await _rows(session) == rows


@pytest.mark.parametrize(
    ("if_missed", "morning"), [(IfMissed.STILL_NEEDED, "open"), (IfMissed.SKIP, "missed")], ids=["still", "skip"]
)
async def test_an_earlier_time_of_the_day_is_missed_once_the_next_comes_only_if_it_may_be(
    database: Database, user_id: UUID, now: Clock, if_missed: IfMissed, morning: str
) -> None:
    now.at = datetime(2027, 1, 4, 6, tzinfo=UTC)
    async with database.transaction(user_id=user_id) as session:
        item_id = await repeating(session, "Take the pills", TWICE.model_copy(update={"if_missed": if_missed}))
        series_id = (await session.execute(select(Series.id).where(Series.item_id == item_id))).scalar_one()
        now.at = datetime(2027, 1, 4, 18, 59, tzinfo=UTC)
        await run(session, AdvanceSeries(series_id=series_id))
        assert await of_day(session, item_id, MONDAY) == [(MORNING, "open"), (EVENING, "open")]
        now.at = datetime(2027, 1, 4, 19, tzinfo=UTC)
        await run(session, AdvanceSeries(series_id=series_id))
        assert await of_day(session, item_id, MONDAY) == [(MORNING, morning), (EVENING, "open")]


@pytest.mark.parametrize(
    ("day", "moments"),
    [
        # 02:30 doesn't exist and is 03:30, as the next one is: they stay two
        (date(2027, 3, 28), ["00:30", "01:30", "01:30", "02:30"]),
        # 02:30 comes twice, and is the first
        (date(2027, 10, 31), ["23:30", "00:30", "02:30", "03:30"]),
    ],
)
async def test_a_day_the_clocks_change_has_every_one_of_its_times(
    database: Database, user_id: UUID, now: Clock, day: date, moments: list[str]
) -> None:
    now.at = datetime.combine(day, time(), tzinfo=UTC) - timedelta(days=2)
    hourly = OnSchedule(rule="FREQ=DAILY", starts_on=day, times=[time(hour, 30) for hour in (1, 2, 3, 4)])
    async with database.transaction(user_id=user_id) as session:
        item_id = await repeating(session, "Check the oven", hourly)
        query = select(Occurrence.due_at).join(Series, Series.id == Occurrence.series_id)
        query = query.where(Series.item_id == item_id, Occurrence.scheduled_on == day).order_by(Occurrence.due_at)
        found = [f"{due_at.astimezone(UTC):%H:%M}" for due_at in await session.scalars(query)]
    assert found == moments


@pytest.mark.parametrize(
    ("had", "times", "today"),
    [
        # The day's 09:00 came, and stays: at another time, it isn't asked for again
        ([time(9)], [time(18)], [(time(9), "done")]),
        ([time(9), EVENING], [time(10), time(21)], [(time(9), "done"), (time(21), "open")]),
        # What is added comes today, and what is taken away leaves the others
        ([time(9)], [time(9), time(18)], [(time(9), "done"), (time(18), "open")]),
        ([time(9), EVENING], [EVENING], [(time(9), "done"), (EVENING, "open")]),
        ([time(9), EVENING], [], [(time(9), "done")]),
    ],
)
async def test_changing_the_times_keeps_the_ones_that_came_and_undo_brings_all_back(  # noqa: PLR0913, PLR0917
    database: Database, user_id: UUID, now: Clock, had: list[time], times: list[time], today: list[tuple[time, str]]
) -> None:
    now.at = datetime(2027, 1, 4, 7, tzinfo=UTC)
    async with database.transaction(user_id=user_id) as session:
        item_id = await repeating(session, "Water the plants", TWICE.model_copy(update={"times": had}))
        # 11:00 in Paris
        now.at = datetime(2027, 1, 4, 10, tzinfo=UTC)
        await run(session, Complete(item_id=item_id))
        before = await _rows(session)
        changed = TWICE.model_copy(update={"times": times})
        said = [(each.on, each.at) for each in await times_ahead(session, item_id, changed)]
        done = await execute(session, SetRepeat(item_id=item_id, repeat=changed), actor=Actor.YOU)
        assert await of_day(session, item_id, MONDAY) == today
        assert said == [(o.due_on, o.due_time) for o in done.value.occurrences if o.status == "open"][:2]
        # Saved again as it is, it adds nothing
        again = await execute(session, SetRepeat(item_id=item_id, repeat=changed), actor=Actor.YOU)
        assert await of_day(session, item_id, MONDAY) == today

        for change_set_id in (again.change_set_id, done.change_set_id):
            assert change_set_id is not None
            await undo(session, change_set_id, actor=Actor.YOU)
        assert await _rows(session) == before
