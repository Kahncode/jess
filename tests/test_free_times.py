"""Three free times to offer for a meeting (features §14): found by code alone, held nowhere, and told once when taken."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from itertools import combinations
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from jess.commands.decisions import views
from jess.commands.free_times.finding import find_times
from jess.commands.free_times.gathering import Around, rules_for
from jess.commands.mail.finding import keep
from jess.commands.mail.setup import save_mailbox
from jess.commands.people.hours import SetPersonHours
from jess.commands.people.persons import AddPerson
from jess.commands.planning.gathering import Gathered, Horizon
from jess.commands.planning.rules import as_spans
from jess.commands.planning.trips import Places
from jess.commands.runs import cards
from jess.commands.scheduling import spans
from jess.commands.scheduling.opening import NewOpening
from jess.commands.travel.between import Around as Travel
from jess.commands.travel.rules import TravelRules
from jess.db.database import Database
from jess.db.decision_models import Decision
from jess.db.offered_time_models import OfferedTimes
from jess.providers.mail import EmailRef, Headers, Person
from jess.settings import JessSettings
from jess.solver import types as solver
from jess.solver.types import Block, Plan, Strength, Week, Why
from tests.agent_run import agent_run
from tests.fake_calendar import ME, event
from tests.planning_desk import PlanningDesk, at, planning_desk
from tests.solver_weeks import broken
from tests.test_run_tools import use
from tests.traveller import CLINIC, traveller

# Paris goes to summer time on the Sunday of this week, New York did two weeks before
MONDAY, PARIS = date(2027, 3, 22), ZoneInfo("Europe/Paris")
START, DAYS = datetime.combine(MONDAY, time(), PARIS).astimezone(UTC), 7
END = datetime.combine(MONDAY + timedelta(days=DAYS), time(), PARIS).astimezone(UTC)
PERIOD = solver.Span(starts_at=START, ends_at=END)
_ZONES = ("Europe/Paris", "America/New_York", "Asia/Kolkata")


def _hours(zone: str, days: frozenset[int], first: int, length: int) -> tuple[spans.Span, ...]:
    """Someone's hours that week, on their own clock."""
    there = spans.LocalRange(time(first), time(min(first + length, 23)))
    return spans.spans_of(lambda day: (there,) if day.weekday() in days else (), ZoneInfo(zone), spans.Span(START, END))


_someone = st.builds(
    _hours,
    st.sampled_from(_ZONES),
    st.frozensets(st.integers(0, 6), min_size=5),
    st.integers(5, 10),
    st.integers(8, 12),
)


@st.composite
def _taken(draw: st.DrawFn) -> solver.Busy:
    starts_at = START + timedelta(minutes=5 * draw(st.integers(0, DAYS * 24 * 12 - 60)))
    ends_at = starts_at + timedelta(minutes=5 * draw(st.integers(6, 60)))
    return solver.Busy(starts_at=starts_at, ends_at=ends_at, is_meeting=draw(st.booleans()))


def _each_day(starts: int, ends: int) -> tuple[solver.Span, ...]:
    days = [datetime.combine(MONDAY + timedelta(days=day), time(), PARIS) for day in range(DAYS)]
    return tuple(solver.Span(starts_at=day.replace(hour=starts), ends_at=day.replace(hour=ends)) for day in days)


@st.composite
def _rules(draw: st.DrawFn) -> tuple[solver.Rule, ...]:
    strength = st.sampled_from(Strength)
    every: list[solver.Rule] = [
        solver.Gap(id=uuid7(), strength=draw(strength), minutes=draw(st.sampled_from([10, 30]))),
        solver.Outside(id=uuid7(), strength=draw(strength), spans=_each_day(12, 13)),
        solver.Limit(id=uuid7(), strength=draw(strength), spans=_each_day(0, 23), minutes=240, counts_meetings=True),
        solver.LongestWithoutBreak(id=uuid7(), strength=draw(strength), minutes=120, break_minutes=15),
        solver.LongestTask(id=uuid7(), strength=draw(strength), minutes=30),
    ]
    return tuple(draw(st.lists(st.sampled_from(every), unique_by=lambda each: each.id)))


def _day(moment: datetime) -> date:
    return moment.astimezone(PARIS).date()


def _breaks(week: Week, starts_at: datetime, *, over_a_wish: bool) -> list[str]:
    """What the meeting would break then, by the solver tests' own check. A wish counts as a rule unless it is said."""
    hours = solver.Within | solver.Outside
    rules = tuple(
        each.model_copy(update={"strength": Strength.ALWAYS}) if not over_a_wish or isinstance(each, hours) else each
        for each in week.rules
    )
    (task,) = week.tasks
    ends_at = starts_at + timedelta(minutes=task.minutes or 0)
    block = Block(task_id=task.id, starts_at=starts_at, ends_at=ends_at, why=Why.PRIORITY)
    plan = Plan(blocks=(block,), not_placed=(), relaxed=(), collisions=())
    return broken(week.model_copy(update={"rules": rules}), plan)


@settings(max_examples=25, deadline=None)
@given(
    st.lists(_someone, min_size=3, max_size=3),
    st.lists(_taken(), max_size=8),
    _rules(),
    st.sampled_from([30, 60, 90]),
    st.sampled_from([0, 20]),
    st.integers(-60, 48 * 60),
)
# The first time is from 23:00 to 0:30, and the next day has room from midnight
@example(
    [_hours("America/New_York", frozenset(range(5)), 9, 12)] * 3,
    [solver.Busy(starts_at=START, ends_at=START + timedelta(hours=23), is_meeting=False)],
    (),
    90,
    0,
    0,
)
def test_the_times_keep_the_rules_and_everyones_hours_and_are_on_other_days_when_they_can(  # noqa: PLR0913, PLR0917
    everyone: list[tuple[spans.Span, ...]],
    busy: list[solver.Busy],
    rules: tuple[solver.Rule, ...],
    minutes: int,
    way: int,
    now: int,
) -> None:
    allowed, meeting_id = everyone[0], uuid7()
    for each in everyone[1:]:
        allowed = spans.meeting(allowed, each)
    task = solver.Task(id=meeting_id, minutes=minutes, allowed=as_spans(allowed), travel_there=way, travel_back=way)
    week = Week(
        period=PERIOD,
        now=START + timedelta(minutes=now),
        tasks=(task,),
        busy=tuple(busy),
        rules=rules_for(meeting_id, rules),
    )
    places = Places(Travel(None, TravelRules(), None), (), {}, {}, {}, {})
    gathered = Gathered(Horizon(MONDAY, 1, PARIS), week, (), {}, {}, (), (), {}, {}, places, week.busy)

    found = find_times(Around(meeting_id, gathered))

    assert len(found) <= 3
    assert not any(one.span.ends_at > two.span.starts_at for one, two in combinations(found, 2))
    for each in found:
        starts_at, ends_at = each.span
        assert ends_at - starts_at == timedelta(minutes=minutes)
        assert _breaks(week, starts_at, over_a_wish=each.over_a_wish) == []
        assert all(any(one.starts_at <= starts_at and ends_at <= one.ends_at for one in hours) for hours in everyone)
    days = {_day(each.span.starts_at) for each in found}
    if len(found) < 3 or len(days) < len(found):
        starts = [START + timedelta(minutes=15 * each) for each in range((END - START) // timedelta(minutes=15))]
        # One that ends after midnight takes the start of the next day
        apart = [
            each
            for each in starts
            if all(each >= one.span.ends_at or each + timedelta(minutes=minutes) <= one.span.starts_at for one in found)
        ]
        assert not any(_day(each) not in days and not _breaks(week, each, over_a_wish=True) for each in apart)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:

        async def now(_: object) -> datetime:
            return desk.now

        # A card's title and the Inbox read the database's clock: once the day has passed, the card would be expired
        for module in (cards, views):
            monkeypatch.setattr(module, "database_now", now)
        yield desk


async def _marta(desk: PlanningDesk) -> UUID:
    """In New York from 9:00 to 12:00: from 15:00 to 18:00 where you are."""
    marta = (await desk.run(AddPerson(name="Marta Silva"))).id
    made = await desk.api.write(f"/api/people/{marta}/addresses", {"channel": "email", "address": "marta@example.com"})
    assert made.status_code == 200, made.text
    weekly = [{"day": day, "starts": "09:00", "ends": "12:00"} for day in range(7)]
    hours = NewOpening.model_validate({"time_zone": "America/New_York", "hours": {"weekly": weekly}})
    await desk.run(SetPersonHours(person_id=marta, opening=hours))
    return marta


async def _ask(desk: PlanningDesk, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    async with agent_run(desk.work, desk.client) as held:
        given = {"space_id": str(desk.space), "minutes": 60, "people": ["Marta"]}
        return await use(desk, held, "calendar_free_times", **given | more)


async def _told(desk: PlanningDesk) -> list[str]:
    """Not from the Inbox: it hides a card once its times are past on the real clock, not the desk's."""
    cards = await desk.desk.rows(Decision)
    return [each.payload["title"] for each in cards if each.kind == "meetings.time_taken"]


async def test_the_times_fit_your_calendar_and_theirs_and_nothing_is_held(desk: PlanningDesk) -> None:
    await desk.task("Outline")
    await _marta(desk)
    desk.busy("Dentist", at(25, 15), at(25, 16, 30))
    before = dict(desk.desk.google.events.kept(ME))

    found = await _ask(desk)

    times = [(datetime.fromisoformat(each["starts_at"]), each["over_a_wish"]) for each in found["times"]]
    assert times == [(at(25, 16, 30), False), (at(26, 15), False), (at(27, 15), False)]
    assert (found["zone"], found["hours_not_known"], found["refusal"]) == ("Europe/Brussels", [], None)
    assert desk.desk.google.events.kept(ME) == before
    assert desk.events() == {}

    nobody = await _ask(desk, people=["Olga"])
    assert (nobody["times"], nobody["not_linked"]) == ([], [{"name": "Olga", "may_be": []}])


async def test_a_calendar_that_cannot_be_read_gives_no_time(desk: PlanningDesk) -> None:
    await desk.task("Outline")
    await _marta(desk)
    desk.desk.google.events.refuses[ME] = 503, {}
    found = await _ask(desk)
    assert (found["times"], found["refusal"]["why"]) == ([], "calendar_unread")


async def test_a_time_taken_before_they_answer_is_told_once(desk: PlanningDesk) -> None:
    await desk.task("Outline")
    await _marta(desk)
    await _ask(desk)

    await desk.desk.copy.sync(desk.now)
    assert await _told(desk) == []
    for name, day in (("Dentist", 26), ("Haircut", 27)):
        desk.busy(name, at(day, 15), at(day, 16))
        desk.now += timedelta(minutes=2)
        await desk.desk.copy.sync(desk.now)
        assert await _told(desk) == ["Sat 26/12 15:00, offered to Marta Silva, is taken"]


@pytest.mark.parametrize("answer", ["email", "event"])
async def test_nothing_is_told_once_they_answered(desk: PlanningDesk, answer: str) -> None:
    await desk.task("Outline")
    await _marta(desk)
    await _ask(desk)
    if answer == "email":
        ref, wrote = EmailRef("m1", "t1"), desk.now + timedelta(minutes=1)
        marta = Person("Marta@example.com", "Marta")
        mail = Headers(ref, wrote, marta, (), (), "Re: Call", sent=False, follows=True, automatic=False)
        async with desk.work.transaction() as session:
            await save_mailbox(session, desk.desk.copy.account, {"next_read_at": desk.now})
            await keep(session, desk.desk.copy.account, [mail])
    else:
        guests = [{"email": ME}, {"email": "marta@example.com"}]
        times = at(26, 15).isoformat(), at(26, 16).isoformat()
        desk.desk.google.events.put(ME, event("Call", *times, attendees=guests))
        desk.now += timedelta(minutes=2)
        await desk.desk.copy.sync(desk.now)
    desk.busy("Dentist", at(25, 15), at(25, 18))
    desk.now += timedelta(minutes=2)
    await desk.desk.copy.sync(desk.now)

    assert await _told(desk) == []
    assert [each.outcome for each in await desk.desk.rows(OfferedTimes)] == ["answered"]


async def test_the_way_to_the_place_is_free_too(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with traveller(settings, database, user_id, tmp_path, monkeypatch) as you:
        await you.planning.task("Outline")
        # Until 9:10 at home, then 15 minutes by bike
        you.planning.busy("Call", at(25, 8), at(25, 9, 10))

        found = await _ask(you.planning, people=[], place=CLINIC, first="2026-12-25", last="2026-12-25")

    assert datetime.fromisoformat(found["times"][0]["starts_at"]) == at(25, 9, 30)
    assert not found["without_travel"]
