"""Getting around on a trip (features §7b): from where you stay, and from home on the days you leave and come back."""

from collections.abc import AsyncIterator
from itertools import pairwise
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.series import clock
from jess.db.calendar_models import CalendarEventRow
from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_google.maps_api import HOME
from tests.planning_desk import a_trip, at
from tests.traveller import CLINIC, Traveller, traveller

HOTEL, TAVERN, MUSEUM = "Hotel Example, Rua Um 1", "Tavern Example, Rua Dois 2", "Museum Example, Rua Tres 3"


@pytest.fixture
async def you(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Traveller]:
    async with traveller(settings, database, user_id, tmp_path, monkeypatch) as you:
        monkeypatch.setattr(clock, "now", lambda: you.planning.now)
        yield you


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


@pytest.mark.parametrize("base", [HOTEL, None])
async def test_what_is_at_home_the_day_you_leave_or_come_back_is_from_home(you: Traveller, base: str | None) -> None:
    for ref, words, latitude in (("hotel", HOTEL, 38.70), ("tavern", TAVERN, 38.71)):
        name, street = words.split(", ")
        you.put(ref, name, street, latitude)
    # On whole days, as one said in a chat without its times
    await you.planning.run(a_trip(at(25, 0), at(29, 0), base_address=base))
    you.meet("Checkup", at(25, 9))
    you.meet("Dinner", at(25, 20), TAVERN)
    you.meet("Concert", at(28, 20))

    await you.sync()

    found = {(row.at, row.way): (row.origin, row.destination, row.mode, row.why) for row in await you.rows()}
    assert found == {
        (at(25, 9), "there"): (HOME, CLINIC, "bike", None),
        (at(25, 10), "back"): (CLINIC, HOME, "bike", None),
        (at(25, 20), "there"): (base, TAVERN, *(("walking", None) if base else (None, "no_base"))),
        (at(25, 21), "back"): (TAVERN, base, *(("walking", None) if base else (None, "no_base"))),
        (at(28, 20), "there"): (HOME, CLINIC, "bike", None),
        (at(28, 21), "back"): (CLINIC, HOME, "bike", None),
    }


@pytest.mark.parametrize(
    ("meeting", "ways"),
    [
        (None, [("home", "airport", "transit")]),
        # Close to the flight: straight on to it
        (9, [("home", "clinic", "bike"), ("clinic", "airport", "transit")]),
        # Time for home in between, where your bike goes back
        (6, [("home", "clinic", "bike"), ("clinic", "home", "bike"), ("home", "airport", "transit")]),
    ],
)
async def test_a_flight_has_its_way_from_where_you_are_and_none_back(
    you: Traveller, meeting: int | None, ways: list[tuple[str, str, str]]
) -> None:
    desk = you.planning
    airport, other = "Airport Example, Piste 1", "Other Airport, Pista 2"
    for ref, words, latitude in (("hotel", HOTEL, 38.70), ("airport", airport, 50.90), ("other", other, 38.75)):
        name, street = words.split(", ")
        you.put(ref, name, street, latitude)
    if meeting is not None:
        you.meet("Checkup", at(25, meeting))
    you.meet("Out", at(25, 10, 30), airport, 120)
    you.meet("In", at(28, 18), other, 120)
    await desk.desk.copy.sync(desk.now)
    rows = {row.title: row for row in await desk.desk.rows(CalendarEventRow)}
    events = [
        {"event_id": rows[name].id, "calendar_id": rows[name].calendar_id, "part": part}
        | {"starts_at": rows[name].starts_at, "ends_at": rows[name].ends_at}
        for name, part in (("Out", "goes"), ("In", "returns"))
    ]
    await desk.run(a_trip(at(25, 10, 30), at(28, 20), base_address=HOTEL, events=events))

    await you.sync()

    names = {HOME: "home", CLINIC: "clinic", airport: "airport", HOTEL: "hotel", other: "other"}
    rows = sorted((row for row in await you.rows() if row.starts_at), key=lambda row: row.starts_at or desk.now)
    assert [(names[row.origin or ""], names[row.destination or ""], row.mode) for row in rows] == [
        *ways,
        ("hotel", "other", "transit"),
    ]
    times = [(starts_at, ends_at) for _, starts_at, ends_at in you.travel()]
    assert all(one[1] <= after[0] for one, after in pairwise(times))
