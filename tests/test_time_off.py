"""Time off from the calendar (features §7b): which events make a space off, what is planned then, and what follows them."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from jess.commands.items.common import Mode
from jess.commands.planning.allowed import DuringOff, where_allowed
from jess.commands.scheduling.can_happen import Book
from jess.commands.scheduling.hours import Hours, WeeklyRange
from jess.commands.scheduling.inheritance import HoursRules, Placed
from jess.commands.scheduling.kinds import HoursRule, Strength
from jess.commands.scheduling.rules import AddRule
from jess.commands.scheduling.scope import Scope
from jess.commands.scheduling.spans import Span, meeting, merged
from jess.commands.scheduling.windows import AddWindow, WindowView
from jess.commands.series import clock
from jess.commands.series.engine import ZoneMode
from jess.commands.spaces import CreateSpace, RenameSpace
from jess.commands.time_off.adding import RecordTimeOff
from jess.commands.time_off.fine import Fine, fine_during
from jess.commands.time_off.off import Off, OffTimes, WhyOff
from jess.commands.time_off.rules import AllowedWindow, DailyHours, TimeOffRules
from jess.db.database import Database
from jess.db.time_off_models import TimeOff
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.fake_calendar import ME, event
from tests.planning_desk import BRUSSELS, PlanningDesk, at, planning_desk

AWAY = {"eventType": "outOfOffice"}
WORK = [{"day": day, "starts": "09:00", "ends": "17:00"} for day in range(5)]
START = datetime(2027, 1, 4, tzinfo=UTC)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    """The account is the one of Work, whose hours are on weekdays; the other space is Personal."""
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        await desk.run(RenameSpace(space_id=desk.api.space, name="Work"))
        await desk.run(AddWindow.model_validate({"name": "Office", "work": True, "hours": {"weekly": WORK}}))
        # A block that starts now would be under way
        desk.busy("Call", at(24, 11), at(24, 12))
        yield desk


async def personal(desk: PlanningDesk) -> UUID:
    return (await desk.run(CreateSpace(name="Personal"))).id


async def periods(desk: PlanningDesk) -> list[tuple[datetime, datetime]]:
    """Those that go on: one that had begun is kept with when it ended."""
    return [(each.starts_at, each.ends_at) for each in await desk.desk.rows(TimeOff) if each.ended_at is None]


async def planned_on(desk: PlanningDesk) -> dict[str, int]:
    """The day of December each task is on."""
    return {title: starts_at.astimezone(BRUSSELS).day for title, (starts_at, *_) in (await desk.blocks()).items()}


async def test_off_work_plans_no_work_and_lends_its_hours_to_personal_tasks(desk: PlanningDesk) -> None:
    mine = await personal(desk)
    evenings = {"name": "Evenings", "hours": {"weekly": [{"day": 4, "starts": "20:00", "ends": "21:00"}]}}
    hours = HoursRule(windows=((await desk.run(AddWindow.model_validate(evenings))).id,))
    await desk.run(AddRule(parameters=hours, strength=Strength.ALWAYS, applies_to=Scope(space_id=mine)))
    await desk.task("Shelves", 180, space_id=mine)
    await desk.task("Quote", 60)
    await desk.replan()
    # Three hours fit in none of its own, and nothing else may be used
    assert await planned_on(desk) == {"Quote": 24}

    desk.busy("Away", at(24, 9), at(26, 0), **AWAY)
    await desk.replan()
    assert await planned_on(desk) == {"Quote": 26, "Shelves": 24}
    office = (at(24, 12), at(24, 17)), (at(25, 9), at(25, 17))
    starts_at, ends_at, _ = (await desk.blocks())["Shelves"]
    assert any(first <= starts_at and ends_at <= last for first, last in office)
    said = [("Work", "time_off", "Away")]
    day = (await desk.api.api.get("/api/days/2026-12-25", params={"zone": "Europe/Brussels"})).json()
    days = (await desk.api.api.get("/api/plan/days", params={"first": "2026-12-25", "last": "2026-12-26"})).json()
    found = [[(each["space"], each["why"], each["title"]) for each in one["off"]] for one in (day, *days)]
    assert found == [said, said, []]
    assert [len(each["event_ids"]) for each in days[0]["off"]] == [1]


async def test_time_off_follows_its_event_and_blocks_move_out_of_its_way(desk: PlanningDesk) -> None:
    await desk.task("Quote", 60)
    await desk.replan()
    assert await planned_on(desk) == {"Quote": 24}

    desk.busy("Away", at(24, 9), at(25, 0), **AWAY)
    assert await desk.poll() == 1
    await desk.keep()
    assert await periods(desk) == [(at(24, 9), at(25, 0))]
    assert await planned_on(desk) == {"Quote": 25}

    desk.busy("Away", at(24, 9), at(27, 0), **AWAY)
    await desk.poll()
    await desk.keep()
    assert await periods(desk) == [(at(24, 9), at(27, 0))]
    assert await planned_on(desk) == {"Quote": 27}

    desk.desk.google.events.delete(ME, "Away")
    await desk.poll()
    assert await periods(desk) == []
    await desk.task("Invoice", 60)
    await desk.replan()
    assert (await planned_on(desk))["Invoice"] == 24


async def test_an_out_of_office_shorter_than_the_days_work_is_busy_time(desk: PlanningDesk) -> None:
    desk.busy("Doctor", at(24, 12), at(24, 14), **AWAY)
    await desk.task("Quote", 60, due=date(2026, 12, 24))
    await desk.replan()
    assert await periods(desk) == []
    assert (await desk.blocks())["Quote"][0] >= at(24, 14)


async def test_off_everywhere_plans_nothing(desk: PlanningDesk) -> None:
    desk.busy("Away", at(24, 9), at(28, 0), **AWAY)
    await desk.task("Quote", 60)
    mine = await personal(desk)
    await desk.task("Shelves", 60, space_id=mine)
    desk.desk.google.events.put(ME, event("Ski week", "2026-12-24", "2026-12-28"))
    said = {"effect_id": uuid7(), "summary": "Off", "space_id": mine, "calendar_id": ME, "event_id": "Ski week"}
    days = {"starts_on": date(2026, 12, 24), "ends_on": date(2026, 12, 28)}
    await desk.run(RecordTimeOff.model_validate(said | days))
    await desk.replan()
    assert await desk.blocks() == {}


@given(
    hours=st.lists(st.tuples(st.integers(0, 6), st.integers(0, 22)), min_size=1, max_size=8, unique=True),
    times=st.lists(st.tuples(st.booleans(), st.integers(0, 160), st.integers(1, 60)), max_size=6),
)
def test_no_time_of_a_space_is_allowed_while_it_is_off(
    hours: list[tuple[int, int]], times: list[tuple[bool, int, int]]
) -> None:
    zone, spaces = ZoneInfo("Europe/Brussels"), (uuid7(), uuid7())
    within = Span(START, START + timedelta(days=7))
    weekly = tuple(WeeklyRange(day=day, starts=time(hour), ends=time(hour + 1)) for day, hour in hours)
    window = {"id": uuid7(), "name": "Some", "zone_mode": ZoneMode.FOLLOWS_ME, "time_zone": None, "work": True}
    book = Book(zone, [WindowView(hours=Hours(weekly=weekly), **window)], HoursRules(), [], within)
    found = []
    for first, start, length in times:
        starts_at = START + timedelta(hours=start)
        ends_at, of = starts_at + timedelta(hours=length), spaces[not first]
        found.append(Off(space_id=of, space="", why=WhyOff.TIME_OFF, title="", starts_at=starts_at, ends_at=ends_at))
    off = OffTimes(tuple(found), frozenset(spaces))
    for space_id in spaces:
        allowed = where_allowed(book, Placed(uuid7(), space_id, None, None, ()), DuringOff(off, {}))
        assert meeting(allowed, off.of(space_id)) == ()
        # Nothing else is lost
        kept = meeting(book.asked.windows(book.every_window), off.of(space_id))
        assert merged([*allowed, *kept]) == book.asked.windows(book.every_window)


_MODES = (None, Mode.CALL, Mode.DEEP)
_ALLOWED = st.builds(
    lambda starts, hours, longest, modes: AllowedWindow(
        starts=time(starts), ends=time(starts + hours), longest_task=longest, modes=modes
    ),
    st.integers(0, 20),
    st.integers(1, 3),
    st.sampled_from((None, 30, 60)),
    st.sampled_from(((), (Mode.CALL,))),
)
_PERIOD = st.tuples(st.integers(0, 160), st.integers(1, 60), st.none() | _ALLOWED, st.integers(0, 22))


@given(
    times=st.lists(_PERIOD, min_size=1, max_size=4),
    minutes=st.sampled_from((None, 30, 60, 90)),
    mode=st.sampled_from(_MODES),
    yes=st.none() | st.integers(0, 166),
)
def test_nothing_is_let_into_time_off_but_by_its_confirmed_rules_or_a_yes_to_it(
    times: list[tuple[int, int, AllowedWindow | None, int]], minutes: int | None, mode: Mode | None, yes: int | None
) -> None:
    """Each hour is looked at by itself. `None` for the rules: you didn't confirm any."""
    zone, hour = ZoneInfo("Europe/Brussels"), timedelta(hours=1)
    space, item_id, within = uuid7(), uuid7(), Span(START, START + timedelta(days=10))
    whole_days = Hours(weekly=tuple(WeeklyRange(day=day, starts=time(), ends=time()) for day in range(7)))
    window = {"id": uuid7(), "name": "Any", "zone_mode": ZoneMode.FOLLOWS_ME, "time_zone": None, "work": False}
    book = Book(zone, [WindowView(hours=whole_days, **window)], HoursRules(), [], within)
    found, fine, ruled = list[Off](), dict[UUID, Fine](), list[tuple[Span, TimeOffRules | None]]()
    for start, length, allowed, closed in times:
        span, period_id = Span(START + start * hour, START + (start + length) * hour), uuid7()
        found.append(
            Off(
                id=period_id,
                space_id=space,
                space="",
                why=WhyOff.TIME_OFF,
                title="",
                starts_at=span[0],
                ends_at=span[1],
            )
        )
        blocked = (DailyHours(starts=time(closed), ends=time(closed + 1)),)
        rules = TimeOffRules(blocked=blocked, allowed=(allowed,)) if allowed else None
        ruled.append((span, rules))
        if rules:
            fine[period_id] = fine_during(rules, span, zone)
    yeses = {item_id: (Span(START + yes * hour, START + (yes + 1) * hour),)} if yes is not None else {}
    off = OffTimes(tuple(found), frozenset({space}), fine, yeses)
    length = {item_id: SimpleNamespace(length=minutes)}
    where = where_allowed(book, Placed(item_id, space, mode, None, ()), DuringOff(off, length))  # type: ignore[arg-type]

    def lets(rules: TimeOffRules | None, local: time) -> bool:
        if rules is None:
            return False
        [allowed], [blocked] = rules.allowed, rules.blocked
        fits = allowed.longest_task is None or (minutes is not None and minutes <= allowed.longest_task)
        return (
            fits
            and (not allowed.modes or mode in allowed.modes)
            and allowed.starts <= local < allowed.ends
            and not blocked.starts <= local < blocked.ends
        )

    for index in range(10 * 24):
        at_hour = Span(START + index * hour, START + (index + 1) * hour)
        local = at_hour.starts_at.astimezone(zone).time()
        over = [rules for span, rules in ruled if meeting((span,), (at_hour,))]
        fits = all(lets(rules, local) for rules in over) or index == yes
        assert (meeting(where, (at_hour,)) == (at_hour,)) == fits
