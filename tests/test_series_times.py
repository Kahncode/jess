"""Something that comes several times a day (features §3, tech §3.2, D190): each time is an occurrence of its own."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute, undo
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Command
from jess.commands.series.commands import OnSchedule, SetRepeat, times_ahead
from jess.commands.series.engine import IfMissed
from jess.commands.series.occurrences import AdvanceSeries, MoveOccurrence, SkipOccurrence
from jess.commands.series.views import repeating as read_repeating
from jess.db.database import Database
from jess.db.series_models import Occurrence, Series
from tests.items import run
from tests.series_desk import Clock, repeating, rows, series_clock


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> Clock:
    return series_clock(monkeypatch)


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
        before = await rows(session)
        ids = {(row["scheduled_on"], row["scheduled_time"]): key for key, row in before.items()}
        cases: list[tuple[Command[Any], list[tuple[time, str]]]] = [
            (Complete(item_id=item_id), [(MORNING, "done"), (EVENING, "open")]),
            (SkipOccurrence(occurrence_id=ids[MONDAY, EVENING]), [(MORNING, "open"), (EVENING, "skipped")]),
            (
                MoveOccurrence(occurrence_id=ids[MONDAY, MORNING], due_on=MONDAY, due_time=time(22)),
                [(EVENING, "open"), (time(22), "open")],
            ),
        ]
        for command, left in cases:
            done = await execute(session, command, actor=Actor.YOU)
            assert await of_day(session, item_id, MONDAY) == left
            assert await of_day(session, item_id, TUESDAY) == [(MORNING, "open"), (EVENING, "open")]
            assert done.change_set_id is not None
            await undo(session, done.change_set_id, actor=Actor.YOU)
            assert await rows(session) == before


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
        before = await rows(session)
        changed = TWICE.model_copy(update={"times": times})
        said = [(each.on, each.at) for each in await times_ahead(session, item_id, changed)]
        done = await execute(session, SetRepeat(item_id=item_id, repeat=changed), actor=Actor.YOU)
        assert await of_day(session, item_id, MONDAY) == today
        assert said == [(o.due_on, o.due_time) for o in done.value.occurrences if o.status == "open"][:2]
        # Weeks of times to come leave the past its room
        assert [o.status for o in done.value.occurrences if o.status != "open"] == ["done"]
        # Saved again as it is, it adds nothing
        again = await execute(session, SetRepeat(item_id=item_id, repeat=changed), actor=Actor.YOU)
        assert await of_day(session, item_id, MONDAY) == today

        for change_set_id in (again.change_set_id, done.change_set_id):
            assert change_set_id is not None
            await undo(session, change_set_id, actor=Actor.YOU)
        assert await rows(session) == before


@pytest.mark.parametrize(
    ("times", "upcoming"),
    [
        ([time(9), time(12), time(15), time(18)], (date(2027, 3, 15), time(15))),
        # With no time, today's isn't late before its day is over
        ([], (date(2027, 3, 15), None)),
    ],
)
async def test_however_many_are_late_the_oldest_and_the_next_are_both_shown(
    database: Database, user_id: UUID, now: Clock, times: list[time], upcoming: tuple[date, time | None]
) -> None:
    now.at = datetime(2027, 1, 4, 6, tzinfo=UTC)
    async with database.transaction(user_id=user_id) as session:
        item_id = await repeating(session, "Water the plants", TWICE.model_copy(update={"times": times}))
        series_id = (await session.execute(select(Series.id).where(Series.item_id == item_id))).scalar_one()
        # Ten weeks later, at 13:00 in Paris
        now.at = datetime(2027, 3, 15, 12, tzinfo=UTC)
        await run(session, AdvanceSeries(series_id=series_id))
        shown = [(o.due_on, o.due_time) for o in (await read_repeating(session, item_id)).occurrences]
    assert shown[0] == (MONDAY, times[0] if times else None)
    assert shown[50] == upcoming
