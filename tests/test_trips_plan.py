"""Planning for a trip (features §7b): days you travel, what waits until you are home, getting around, its project."""

from collections import Counter
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.items.common import Preset
from jess.commands.items.lifecycle import Complete
from jess.commands.planning.passed import find_slipped, put_off
from jess.commands.scheduling.kinds import LimitTravelDayRule
from jess.commands.scheduling.rules import AddRule
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.commands.trips.commands import RemoveTrip, TripView
from jess.commands.trips.placing import judge_places
from jess.commands.trips.waiting import WAITS, AnswerWaits
from jess.db.calendar_models import CalendarEventRow
from jess.db.database import Database
from jess.db.models import Decision, Item, PlannedBlock
from jess.settings import JessSettings
from tests.planning_desk import BRUSSELS, PlanningDesk, a_trip, at
from tests.traveller import Traveller, traveller

HOTEL, TAVERN, MUSEUM = "Hotel Example, Rua Um 1", "Tavern Example, Rua Dois 2", "Museum Example, Rua Tres 3"


@pytest.fixture
async def you(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Traveller]:
    """Nothing fits today, Thursday. This week and the next are planned."""
    async with traveller(settings, database, user_id, tmp_path, monkeypatch) as you:
        monkeypatch.setattr(clock, "now", lambda: you.planning.now)
        you.planning.busy("Busy", at(24, 9), at(24, 18))
        await you.planning.run(ChangeSettings(planning_weeks=2))
        yield you


async def judge(you: Traveller) -> list[Decision]:
    """What the job does. The cards about what waits: the database's clock is past these trips, so no answer is taken."""
    desk = you.planning
    async with desk.work.transaction() as session:
        await judge_places(session, desk.client, you.known, desk.now)
    return [each for each in await desk.desk.rows(Decision) if each.kind == WAITS]


async def day_of(desk: PlanningDesk, title: str) -> datetime:
    """When its last block is."""
    rows = [each for each in await desk.desk.rows(PlannedBlock) if each.item_id == desk.ids[title]]
    return max(each.starts_at for each in rows if each.starts_at).astimezone(BRUSSELS)


async def test_a_day_you_travel_has_two_hours_of_tasks_unless_one_is_urgent(you: Traveller) -> None:
    desk = you.planning
    await desk.run(AddRule(parameters=LimitTravelDayRule(minutes=120)))
    desk.busy("There", at(26, 0), at(27, 0), eventType="outOfOffice")
    desk.busy("Later", at(28, 0), at(31, 0) + timedelta(days=4), eventType="outOfOffice")
    await desk.run(a_trip(at(25, 10), at(27, 20)))
    for number in range(6):
        await desk.task(f"Short {number}", 60)
    await desk.replan()
    assert Counter(starts_at.day for starts_at, _, _ in (await desk.blocks()).values()) == {25: 2, 27: 2}

    await desk.task("Quote", 180, due=at(25, 0).date())
    planned = await desk.replan()

    assert (await day_of(desk, "Quote")).day == 25
    assert planned.result is not None
    assert [(each.day.day, each.minutes) for each in planned.result.over_limit] == [(25, 60)]


async def a_trip_with_keys(you: Traveller, **more: Any) -> TripView:  # noqa: ANN401
    """Two errands planned for Friday, then a trip from Friday to Monday."""
    desk = you.planning
    await desk.task("Pick up the keys", 60, **more)
    await you.place("Pick up the keys", 50.86)
    await desk.task("Write the letter", 60)
    await desk.replan()
    assert {starts_at.day for starts_at, _, _ in (await desk.blocks()).values()} == {25}
    return await desk.run(a_trip(at(25, 8), at(28, 22)))


async def test_what_is_in_your_city_waits_unless_you_untick_it(you: Traveller) -> None:
    desk = you.planning
    await a_trip_with_keys(you)

    [card] = await judge(you)

    assert card.payload["title"] == "1 task waits until you're back from Lisbon"
    assert (await desk.blocks()).keys() == {"Write the letter"}

    await desk.run(AnswerWaits(decision_id=card.id, confirmed=True, left_out=(desk.ids["Pick up the keys"],)))
    # Yours to say: looked at again, it stays so
    assert len(await judge(you)) == 1
    await desk.replan()
    assert (await day_of(desk, "Pick up the keys")).day == 25


async def test_a_trip_that_is_off_gives_back_what_waited(you: Traveller) -> None:
    desk = you.planning
    trip = await a_trip_with_keys(you)
    await judge(you)
    async with desk.work.transaction() as session:
        off = await execute(session, RemoveTrip(trip_id=trip.id), actor=Actor.YOU)
    await desk.replan()
    assert (await day_of(desk, "Pick up the keys")).day == 25

    assert off.change_set_id is not None
    assert (await desk.desk.undo(off.change_set_id)).status_code == 200
    await desk.replan()
    assert await day_of(desk, "Pick up the keys") >= at(29, 0)


async def test_what_is_due_on_the_trip_is_offered_before_it(you: Traveller) -> None:
    desk = you.planning
    desk.busy("Full", at(25, 9), at(25, 16))
    await desk.task("Pack", 120, due=at(25, 0).date())
    await desk.task("Pick up the keys", 60, due=at(28, 0).date())
    await you.place("Pick up the keys", 50.86)
    await desk.replan()
    assert (await day_of(desk, "Pick up the keys")).day == 26
    await desk.run(Complete(item_id=desk.ids["Pack"]))
    await desk.run(a_trip(at(26, 8), at(29, 22)))

    await judge(you)
    assert await desk.keep()

    assert (await day_of(desk, "Pick up the keys")).day == 25


async def test_a_time_that_passes_while_it_waits_is_no_slip_and_never_put_off(you: Traveller) -> None:
    desk = you.planning
    await a_trip_with_keys(you)
    # You pinned it there, so it stays there
    await desk.move("Pick up the keys", at(25, 14), at(25, 15))
    await judge(you)
    keys, letter = desk.ids["Pick up the keys"], desk.ids["Write the letter"]
    assert (await day_of(desk, "Pick up the keys")).day == 25

    async def slipped() -> set[UUID]:
        async with desk.work.transaction() as session:
            return {each.item_id for each in await find_slipped(session, desk.now)}

    desk.now = at(26, 11)
    assert await slipped() == {letter}
    desk.now = at(29, 8)
    await desk.replan()

    assert await day_of(desk, "Pick up the keys") >= desk.now
    async with desk.work.transaction() as session:
        assert [len((await put_off(session, each)).times) for each in (keys, letter)] == [0, 1]


@pytest.mark.parametrize("by", ["public transport", "bike"])
async def test_on_a_trip_the_way_is_from_where_you_stay_on_foot_or_by_public_transport(
    you: Traveller,
    by: str,
) -> None:
    for ref, words, latitude in (("hotel", HOTEL, 38.70), ("tavern", TAVERN, 38.71), ("museum", MUSEUM, 38.75)):
        name, street = words.split(", ")
        you.put(ref, name, street, latitude)
    await you.planning.run(a_trip(at(25, 8), at(28, 22), base_address=HOTEL, bike=by == "bike"))
    you.meet("Dinner", at(25, 20), TAVERN)
    you.meet("Visit", at(26, 10), MUSEUM)
    # And at home again, as ever
    you.meet("Checkup", at(29, 14))

    await you.sync()

    assert [(name, starts_at.day) for name, starts_at, _ in you.travel()] == [
        *[("Travel on foot", 25)] * 2,
        *[(f"Travel by {by}", 26)] * 2,
        *[("Travel by bike", 29)] * 2,
    ]
    ends = {(row.origin, row.destination) for row in await you.rows()}
    assert {(HOTEL, TAVERN), (TAVERN, HOTEL)} <= ends


async def test_a_flight_has_its_way_from_where_you_are_and_none_back(you: Traveller) -> None:
    desk = you.planning
    airport, other = "Airport Example, Piste 1", "Other Airport, Pista 2"
    for ref, words, latitude in (("hotel", HOTEL, 38.70), ("airport", airport, 50.90), ("other", other, 38.75)):
        name, street = words.split(", ")
        you.put(ref, name, street, latitude)
    you.meet("Out", at(25, 10), airport, 120)
    you.meet("In", at(28, 18), other, 120)
    await desk.desk.copy.sync(desk.now)
    rows = {row.title: row for row in await desk.desk.rows(CalendarEventRow)}
    events = [
        {"event_id": rows[name].id, "calendar_id": rows[name].calendar_id, "part": part}
        | {"starts_at": rows[name].starts_at, "ends_at": rows[name].ends_at}
        for name, part in (("Out", "goes"), ("In", "returns"))
    ]
    await desk.run(a_trip(at(25, 10), at(28, 20), base_address=HOTEL, events=events))

    await you.sync()

    assert {(row.origin.split(",")[0], row.destination) for row in await you.rows() if row.origin} == {
        ("12 Example Street", airport),
        ("Hotel Example", other),
    }
    assert {name for name, _, _ in you.travel()} == {"Travel by public transport"}


async def test_a_trip_goes_under_the_project_you_have_for_it_or_a_new_one_with_its_days(you: Traveller) -> None:
    desk = you.planning

    async def projects() -> dict[str, tuple[Any, Any]]:
        rows = await desk.desk.rows(Item)
        return {row.title: (row.time_box_start, row.time_box_end) for row in rows if row.preset == Preset.PROJECT}

    had = await desk.task("Lisbon in winter", None, preset=Preset.PROJECT)
    linked = await desk.run(a_trip(at(25, 8), at(28, 22)))
    assert (linked.project_id, await projects()) == (had, {"Lisbon in winter": (None, None)})

    async with desk.work.transaction() as session:
        made = await execute(session, a_trip(at(29, 8), at(31, 0), place="Porto"), actor=Actor.YOU)
    assert (await projects())["Porto"] == (at(29, 0).date(), at(30, 0).date())
    assert made.change_set_id is not None
    assert (await desk.desk.undo(made.change_set_id)).status_code == 200
    assert (await projects()).keys() == {"Lisbon in winter"}
