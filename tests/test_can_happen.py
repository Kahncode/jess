"""
When an item can happen (features §7, tech §3.6): inheritance level by level, and where your side and theirs meet.

You live in Paris. Its clocks change on 28/03/27 and 31/10/27; New York's on 14/03/27 and 07/11/27.
"""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode, Preset
from jess.commands.places.commands import NewPlace, SetPlace
from jess.commands.places.views import PlaceSource
from jess.commands.scheduling.can_happen import if_it_said, when_it_can_happen
from jess.commands.scheduling.item_hours import ItemHours, SetItemHours, TheirOpening
from jess.commands.scheduling.kinds import HoursRule, LimitWeekRule, Strength
from jess.commands.scheduling.opening import NewOpening, SetOpeningHours
from jess.commands.scheduling.parts import CanHappen, Side, Unmet, UsualHours
from jess.commands.scheduling.rules import AddRule
from jess.commands.scheduling.scope import Scope
from jess.commands.scheduling.windows import AddWindow
from jess.commands.settings import ChangeSettings
from jess.commands.trips.commands import AddTrip
from jess.db.database import Database
from jess.providers.events import Period
from tests.items import item, run, space

ALL_WEEK, WEEKDAYS = range(7), range(5)
# Monday 11/01/27 to the next: no clock changes near
WEEK = (date(2027, 1, 11), date(2027, 1, 18))


@pytest.fixture
async def session(database: Database, user_id: UUID) -> AsyncIterator[AsyncSession]:
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings(home_time_zone="Europe/Paris"))
        yield session


def hours(days: range | tuple[int, ...], *ranges: tuple[str, str], dates: Any = ()) -> dict[str, Any]:  # noqa: ANN401
    weekly = [{"day": day, "starts": starts, "ends": ends} for day in days for starts, ends in ranges]
    return {"weekly": weekly, "dates": dates}


async def window(session: AsyncSession, name: str, given: dict[str, Any], **zone: str) -> UUID:
    return (await run(session, AddWindow.model_validate({"name": name, "hours": given, **zone}))).id


async def reached(session: AsyncSession, zone: str, given: dict[str, Any], **of: Any) -> None:  # noqa: ANN401
    opening = NewOpening.model_validate({"time_zone": zone, "hours": given})
    await run(session, SetOpeningHours(opening=opening, **of))


async def at_the_bank(session: AsyncSession, title: str = "Sign the papers", **fields: Any) -> tuple[UUID, UUID]:  # noqa: ANN401
    """A task there, and the place."""
    task = await item(session, title, space_id=await space(session, "Personal"), **fields)
    bank = NewPlace(source=PlaceSource.TYPED, address="1 Example Street")
    placed = await run(session, SetPlace(item_id=task.id, place=bank))
    assert placed.place_id is not None
    return task.id, placed.place_id


async def when(session: AsyncSession, item_id: UUID, first: date, until: date) -> CanHappen:
    period = Period(starts_at=datetime.combine(first, time(), UTC), ends_at=datetime.combine(until, time(), UTC))
    return (await when_it_can_happen(session, [item_id], period))[item_id]


def in_utc(found: CanHappen) -> list[str]:
    return [f"{each.starts_at:%d/%m %H:%M}-{each.ends_at.astimezone(UTC):%H:%M}" for each in found.ranges]


async def test_the_nearest_level_that_says_something_wins(session: AsyncSession) -> None:
    space_id = await space(session, "Work")
    project = await item(session, "Contoso", preset=Preset.PROJECT, space_id=space_id)
    part = await item(session, "Quote", preset=Preset.PROJECT, parent_id=project.id)
    call = await item(session, "Call them", parent_id=part.id, mode=Mode.CALL)
    write = await item(session, "Write it", parent_id=part.id)
    names = ("Any", "Space", "Project", "Part", "Calls", "Own")
    windows = {
        name: await window(session, name, hours(ALL_WEEK, (f"{9 + n:02}:00", f"{10 + n:02}:00")))
        for n, name in enumerate(names)
    }

    async def said(item_id: UUID) -> tuple[list[str], int]:
        found = await when(session, item_id, *WEEK)
        return [each.name for each in found.windows.windows], len(found.ranges)

    # Nothing speaks for them: any of the windows, which touch and make one range a day
    assert await said(call.id) == (list(names), 7)
    levels = [
        ("Any", Scope(), "Any"),
        ("Space", Scope(space_id=space_id), "Space"),
        ("Project", Scope(item_id=project.id), "Project"),
        ("Part", Scope(item_id=part.id), "Part"),
        # Of the task that is a call only
        ("Calls", Scope(mode=Mode.CALL), "Part"),
        # Of one task only: it differs from its project
        ("Own", Scope(item_id=call.id), "Part"),
    ]
    for name, scope, other in levels:
        await run(session, AddRule(parameters=HoursRule(windows=(windows[name],)), applies_to=scope))
        assert (await said(call.id), await said(write.id)) == (([name], 7), ([other], 7))

    # Days are inherited apart from windows, until the task gives its own
    await run(session, SetItemHours(item_id=project.id, hours=ItemHours(days=(1, 2, 3))))
    # The project's windows went with what it said before; the part's stay nearer
    assert (await said(call.id), await said(write.id)) == ((["Own"], 3), (["Part"], 3))
    await run(session, SetItemHours(item_id=call.id, hours=ItemHours(days=(4,))))
    found = await when(session, call.id, *WEEK)
    assert found.days is not None
    assert (found.days.said_by.item_id, found.windows.said_by and found.windows.said_by.mode) == (call.id, Mode.CALL)
    assert found.usual == (UsualHours(days=(4,), starts=time(13), ends=time(14)),)


@pytest.mark.parametrize(
    ("first", "until", "expected"),
    [
        # Paris goes from UTC+1 to UTC+2, New York stays at UTC-4
        (date(2027, 3, 27), date(2027, 3, 29), ["27/03 13:00-16:00", "28/03 13:00-15:00"]),
        # Paris goes from UTC+2 to UTC+1, New York stays at UTC-4
        (date(2027, 10, 30), date(2027, 11, 1), ["30/10 13:00-15:00", "31/10 13:00-16:00"]),
    ],
)
async def test_a_place_in_another_time_zone_is_met_over_your_clock_changes(
    session: AsyncSession, first: date, until: date, expected: list[str]
) -> None:
    task, place = await at_the_bank(session)
    await window(session, "Work", hours(ALL_WEEK, ("09:00", "17:00")))
    await reached(session, "America/New_York", hours(ALL_WEEK, ("09:00", "17:00")), place_id=place)
    assert in_utc(await when(session, task, first, until)) == expected


async def test_on_a_trip_your_hours_are_there_and_a_places_stay_its_own(session: AsyncSession) -> None:
    task, place = await at_the_bank(session)
    await window(session, "Work", hours(ALL_WEEK, ("09:00", "17:00")))
    await reached(session, "Europe/Paris", hours(ALL_WEEK, ("09:00", "17:00")), place_id=place)
    # From Monday evening: Lisbon is an hour behind Paris
    times = {"starts_at": datetime(2027, 1, 11, 18, tzinfo=UTC), "ends_at": datetime(2027, 1, 15, 18, tzinfo=UTC)}
    await run(session, AddTrip.model_validate({"place": "Lisbon", "time_zone": "Europe/Lisbon", **times}))
    assert in_utc(await when(session, task, date(2027, 1, 11), date(2027, 1, 13))) == [
        "11/01 08:00-16:00",
        "12/01 09:00-16:00",
    ]


async def test_a_range_over_the_change_itself_loses_or_gains_an_hour(session: AsyncSession) -> None:
    task = await item(session, "Watch the sky", space_id=await space(session, "Personal"))
    await window(session, "Night", hours((6,), ("01:00", "04:00")))
    spring = await when(session, task.id, date(2027, 3, 27), date(2027, 3, 29))
    autumn = await when(session, task.id, date(2027, 10, 30), date(2027, 11, 1))
    assert (in_utc(spring), in_utc(autumn)) == (["28/03 00:00-02:00"], ["30/10 23:00-03:00"])


async def test_exceptions_on_dates_a_fixed_window_and_midnight(session: AsyncSession) -> None:
    task = await item(session, "Call Tokyo", space_id=await space(session, "Work"))
    dates = [{"on": "2027-01-12"}, {"on": "2027-01-13", "ranges": [{"starts": "22:00", "ends": "00:00"}]}]
    given = hours((0, 1, 2, 3), ("09:00", "10:00"), dates=dates)
    await window(session, "Theirs", given, zone_mode="fixed", time_zone="Asia/Tokyo")
    found = await when(session, task.id, *WEEK)
    # Tuesday has none, Wednesday its own, to the end of the day there
    assert in_utc(found) == ["11/01 00:00-01:00", "13/01 13:00-15:00", "14/01 00:00-01:00"]
    # The line says the usual week, in your time zone
    assert found.usual == (UsualHours(days=(0, 1, 2, 3), starts=time(1), ends=time(2)),)


async def test_what_can_not_happen_says_which_sides_do_not_meet(session: AsyncSession) -> None:
    task, place = await at_the_bank(session, mode=Mode.CALL)
    work = await window(session, "Work", hours(WEEKDAYS, ("09:00", "11:00"), ("14:00", "16:00")))
    await reached(session, "Europe/Paris", hours((5,), ("10:00", "12:00")), place_id=place)

    async def unmet(*period: date) -> Unmet | None:
        found = await when(session, task, *(period or WEEK))
        assert (found.ranges == ()) == (found.unmet is not None)
        return found.unmet

    assert await unmet() == Unmet(one=(Side.WINDOWS,), other=Side.PLACE)
    # A Sunday: the windows have no time of their own
    assert await unmet(date(2027, 1, 17), date(2027, 1, 18)) == Unmet(one=(), other=Side.WINDOWS)

    await reached(session, "Europe/Paris", hours(WEEKDAYS, ("10:00", "15:00")), place_id=place)
    assert await unmet() is None
    # Each two of the three meet, the three never do
    await reached(session, "Europe/Paris", hours(WEEKDAYS, ("09:00", "10:00"), ("12:00", "13:00")), mode=Mode.CALL)
    assert await unmet() == Unmet(one=(Side.WINDOWS, Side.PLACE), other=Side.MODE)

    await run(session, SetItemHours(item_id=task, hours=ItemHours(windows=(work,), days=(5, 6))))
    assert await unmet() == Unmet(one=(Side.WINDOWS,), other=Side.DAYS)


async def test_opening_hours_set_from_a_task_are_its_place_s_or_its_own(session: AsyncSession) -> None:
    space_id = await space(session, "Personal")
    task = (await item(session, "Call the bank", space_id=space_id)).id
    await window(session, "Work", hours(WEEKDAYS, ("08:00", "18:00")))
    period = Period(starts_at=datetime.combine(WEEK[0], time(), UTC), ends_at=datetime.combine(WEEK[1], time(), UTC))

    async def say(item_id: UUID, given: dict[str, Any] | None) -> list[tuple[time, UUID | None, UUID | None]]:
        """Set them, and what the task then has: from when, and whose they are."""
        opening = NewOpening.model_validate({"time_zone": "Europe/Paris", "hours": given}) if given else None
        said = ItemHours(theirs=TheirOpening(opening=opening))
        tried = await if_it_said(session, item_id, said, period)
        await run(session, SetItemHours(item_id=item_id, hours=said))
        # What the form shows before it is saved is what it then is
        assert tried == await when(session, item_id, *WEEK)
        return [(each.hours.weekly[0].starts, each.place_id, each.item_id) for each in tried.theirs]

    assert await say(task, hours(WEEKDAYS, ("09:00", "16:00"))) == [(time(9), None, task)]
    bank = NewPlace(source=PlaceSource.TYPED, address="1 Example Street")
    place = (await run(session, SetPlace(item_id=task, place=bank))).place_id
    # Its own stay while the place has none
    assert (await when(session, task, *WEEK)).theirs[0].item_id == task
    assert await say(task, hours(WEEKDAYS, ("10:00", "15:00"))) == [(time(10), place, None)]
    other = (await item(session, "Sign the papers", space_id=space_id)).id
    await run(session, SetPlace(item_id=other, place=bank))
    assert (await when(session, other, *WEEK)).theirs[0].place_id == place
    # Removed: at any time, without the ones it had before it had a place
    assert await say(task, None) == []


async def test_a_task_set_back_has_what_is_above_it(session: AsyncSession) -> None:
    space_id = await space(session, "Work")
    project = await item(session, "Contoso", preset=Preset.PROJECT, space_id=space_id)
    task = await item(session, "Quote", parent_id=project.id)
    theirs, own = [await window(session, name, hours(WEEKDAYS, ("09:00", "11:00"))) for name in ("Work", "Late")]
    await run(session, SetItemHours(item_id=project.id, hours=ItemHours(windows=(theirs,), days=(1, 2))))
    inherited = await when(session, task.id, *WEEK)
    assert (inherited.above.windows, inherited.above.days) == (inherited.windows, inherited.days)

    await run(session, SetItemHours(item_id=task.id, hours=ItemHours(windows=(own,), days=(4,))))
    found = await when(session, task.id, *WEEK)
    assert ([each.name for each in found.windows.windows], found.above) == (["Late"], inherited.above)
    await run(session, SetItemHours(item_id=task.id, hours=ItemHours()))
    assert await when(session, task.id, *WEEK) == inherited


async def test_the_hours_and_the_weekly_limit_keep_their_own_strength(session: AsyncSession) -> None:
    project = await item(session, "Contoso", preset=Preset.PROJECT, space_id=await space(session, "Work"))
    on = Scope(item_id=project.id)
    await run(session, AddRule(parameters=HoursRule(days=(1,)), strength=Strength.ASK_FIRST, applies_to=on))
    await run(session, AddRule(parameters=LimitWeekRule(minutes=960), strength=Strength.ALWAYS, applies_to=on))

    async def strengths(said: ItemHours) -> dict[str, Strength]:
        rules = await run(session, SetItemHours(item_id=project.id, hours=said))
        return {rule.parameters.kind: rule.strength for rule in rules}

    said = ItemHours(days=(2,), week_minutes=960)
    assert await strengths(said) == {"hours": Strength.ASK_FIRST, "limit_week": Strength.ALWAYS}
    chosen = said.model_copy(update={"strength": Strength.ALWAYS})
    assert await strengths(chosen) == {"hours": Strength.ALWAYS, "limit_week": Strength.ALWAYS}
