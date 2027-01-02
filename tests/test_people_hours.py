"""
A call is planned only when everyone in it can be reached (features §16c, tech §3.6, D140).

The plan is checked quarter by quarter on each person's own clock, apart from Jess's own code for ranges of time.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import PageKind
from jess.commands.people.hours import ClaimPersonHours, SetPersonHours
from jess.commands.people.items import SetItemPeople
from jess.commands.people.views import at_page
from jess.commands.planning.allowed import DuringOff, where_allowed
from jess.commands.planning.result import DidNotFit
from jess.commands.planning.rules import as_spans
from jess.commands.planning.runs import PlanRunView
from jess.commands.scheduling.can_happen import Book
from jess.commands.scheduling.hours import Hours, WeeklyRange
from jess.commands.scheduling.inheritance import HoursRules, Placed
from jess.commands.scheduling.opening import KnownOpening, NewOpening
from jess.commands.scheduling.parts import NamedPerson, Side
from jess.commands.scheduling.spans import Span
from jess.commands.scheduling.windows import WindowView
from jess.commands.series.engine import ZoneMode
from jess.commands.time_off.off import OffTimes
from jess.db.database import Database
from jess.db.people_models import Person
from jess.settings import JessSettings
from jess.solver import Week, solve
from jess.solver import types as solver
from tests.planning_desk import PlanningDesk, at, planning_desk

_QUARTER = timedelta(minutes=15)
# Mondays of 2027 whose week changes a clock: New York's, Paris', Sydney's, Paris', New York's; and one that doesn't
_WEEKS = (
    date(2027, 3, 8),
    date(2027, 3, 22),
    date(2027, 3, 29),
    date(2027, 10, 25),
    date(2027, 11, 1),
    date(2027, 6, 7),
)
# Calcutta is half an hour off
_ZONES = ("Europe/Paris", "America/New_York", "Australia/Sydney", "Asia/Kolkata", "UTC")


@dataclass(frozen=True)
class _Someone:
    zone: str
    days: frozenset[int]
    # In quarters of an hour from midnight
    first: int
    last: int

    @property
    def hours(self) -> Hours:
        starts, ends = (time(each // 4, each % 4 * 15) for each in (self.first, self.last))
        return Hours(weekly=tuple(WeeklyRange(day=day, starts=starts, ends=ends) for day in sorted(self.days)))

    def is_there(self, moment: datetime) -> bool:
        """For the quarter that starts then, on their own clock."""
        here = moment.astimezone(ZoneInfo(self.zone))
        return here.weekday() in self.days and self.first <= here.hour * 4 + here.minute // 15 < self.last


_someone = st.builds(
    lambda zone, days, first, length: _Someone(zone, days, first, min(first + length, 95)),
    st.sampled_from(_ZONES),
    st.frozensets(st.integers(0, 6), min_size=2),
    st.integers(0, 80),
    st.integers(12, 60),
)


@settings(max_examples=60, deadline=None)
@given(st.sampled_from(_WEEKS), _someone, st.lists(_someone, min_size=2, max_size=2))
def test_a_call_with_two_people_is_only_where_both_and_you_can(
    monday: date, you: _Someone, two: list[_Someone]
) -> None:
    starts_at = datetime.combine(monday, time(), ZoneInfo(you.zone)).astimezone(UTC)
    ends_at = datetime.combine(monday + timedelta(days=7), time(), ZoneInfo(you.zone)).astimezone(UTC)
    window = WindowView(
        id=uuid7(), name="Day", zone_mode=ZoneMode.FOLLOWS_ME, time_zone=None, hours=you.hours, work=False
    )
    people = tuple(NamedPerson(id=uuid7(), name="Someone") for _ in two)
    nothing: dict[str, Any] = {"place_id": None, "item_id": None, "mode": None}
    openings = [
        KnownOpening(**nothing, person_id=person.id, time_zone=each.zone, hours=each.hours)
        for person, each in zip(people, two, strict=True)
    ]
    book = Book(ZoneInfo(you.zone), [window], HoursRules(), openings, Span(starts_at, ends_at))
    call = Placed(uuid7(), uuid7(), None, None, (), people)

    allowed = as_spans(where_allowed(book, call, DuringOff(OffTimes(), {})))
    task = solver.Task(id=call.id, minutes=60, allowed=allowed)
    plan = solve(Week(period=solver.Span(starts_at=starts_at, ends_at=ends_at), now=starts_at, tasks=(task,)))

    quarters = [starts_at + _QUARTER * index for index in range((ends_at - starts_at) // _QUARTER)]
    free = {each for each in quarters if all(one.is_there(each) for one in (you, *two))}
    if any({each + _QUARTER * index for index in range(4)} <= free for each in free):
        (block,) = plan.blocks
        minutes = [block.starts_at + timedelta(minutes=each) for each in range(60)]
        assert block.ends_at - block.starts_at == timedelta(minutes=60)
        assert all(one.is_there(each) for one in (you, *two) for each in minutes)
    else:
        assert plan.blocks == ()


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def _person(desk: PlanningDesk, name: str) -> UUID:
    page = await desk.run(CreatePage(kind=PageKind.PERSON, name=name))
    async with desk.work.transaction() as session:
        return await at_page(session, Person, page.path)


def _every_day(zone: str, starts: str, ends: str) -> NewOpening:
    weekly = [{"day": day, "starts": starts, "ends": ends} for day in range(7)]
    return NewOpening.model_validate({"time_zone": zone, "hours": {"weekly": weekly}})


def _left_out(planned: PlanRunView) -> tuple[DidNotFit, ...]:
    assert planned.result is not None, planned.refusal
    return planned.result.did_not_fit


async def test_the_reason_names_both_people_and_their_hours_until_they_meet(desk: PlanningDesk) -> None:
    marta, tom = await _person(desk, "Marta"), await _person(desk, "Tom")
    call = await desk.task("Call them", 60)
    await desk.run(SetItemPeople(item_id=call, person_ids=(marta, tom), reach_people=True))
    # 15:00 to 18:00 where you are, and 10:00 to 11:30
    york, kolkata = _every_day("America/New_York", "09:00", "12:00"), _every_day("Asia/Kolkata", "14:30", "16:00")
    await desk.run(SetPersonHours(person_id=marta, opening=york))
    await desk.run(SetPersonHours(person_id=tom, opening=kolkata))

    (left,) = _left_out(await desk.replan())

    assert left.unmet is not None
    assert (left.unmet.one, left.unmet.other) == ((Side.PERSON,), Side.PERSON)
    said = [(each.name, NewOpening(time_zone=each.time_zone, hours=each.hours)) for each in left.unmet.people]
    assert said == [("Marta", york), ("Tom", kolkata)]
    assert await desk.blocks() == {}

    # Hours someone claims count for nothing; yours do at the next replan
    later = _every_day("Asia/Kolkata", "14:30", "21:30")
    await desk.run(ClaimPersonHours(person_id=tom, opening=later, claimed_by="an email from Tom"))
    assert len(_left_out(await desk.replan())) == 1
    await desk.run(SetPersonHours(person_id=tom, opening=later))
    assert _left_out(await desk.replan()) == ()
    starts_at, ends_at, _ = (await desk.blocks())["Call them"]
    assert (starts_at.astimezone(at(24, 0).tzinfo).hour, ends_at - starts_at) == (15, timedelta(hours=1))

    # What is planned already moves with them: from 17:00
    await desk.run(SetPersonHours(person_id=marta, opening=_every_day("America/New_York", "11:00", "12:00")))
    await desk.run(SetPersonHours(person_id=tom, opening=_every_day("Asia/Kolkata", "21:00", "23:00")))
    assert _left_out(await desk.replan()) == ()
    assert (await desk.blocks())["Call them"][0] == at(24, 17)


async def test_hours_change_nothing_for_an_item_that_does_not_need_to_reach_them(desk: PlanningDesk) -> None:
    tom = await _person(desk, "Tom")
    present = await desk.task("Buy a present", 60)
    # In the middle of your night
    await desk.run(SetPersonHours(person_id=tom, opening=_every_day("Europe/Brussels", "02:00", "04:00")))
    await desk.run(SetItemPeople(item_id=present, person_ids=(tom,), reach_people=True))
    (left,) = _left_out(await desk.replan())
    assert left.unmet is not None
    assert [each.name for each in left.unmet.people] == ["Tom"]

    await desk.run(SetItemPeople(item_id=present, person_ids=(tom,), reach_people=False))
    assert _left_out(await desk.replan()) == ()
    assert set(await desk.blocks()) == {"Buy a present"}
