"""
Travel times and the way you would go (features §7, tech §3.7), by your rules.

Jess with the real `secrets` service and a fake Google beyond it. Positions are around an invented home.
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.places.memory import KEPT, PlaceMemory
from jess.commands.travel.choosing import Choice, ModeReason, choose_mode
from jess.commands.travel.memory import RouteMemory
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.times import Travel, TravelTime, Trip, Unknown, WhyUnknown, travel_time
from jess.db.database import Database
from jess.providers.places import Position
from jess.providers.routes import Moment
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.connected_jess import ConnectedJess, connected_jess
from tests.fake_google.maps_api import HOME, ROUTES_HOST
from tests.test_places import _give_key, _live_at

# The fake Google refuses times by the real clock, as Google does
NOW = datetime.now(UTC)
TOMORROW = Moment(NOW + timedelta(days=1), arriving=True)
# The fake Google's home is at 50.85, 4.35. A hundredth of a degree north is 1.1 km
AT_HOME = Position(50.85, 4.35)
NEAR, ACROSS_TOWN, FAR = Position(50.86, 4.35), Position(50.88, 4.35), Position(51.05, 4.35)
ELSEWHERE, NEXT_TO_ELSEWHERE = Position(43.60, 1.44), Position(43.63, 1.44)


@dataclass
class Traveller:
    jess: ConnectedJess
    database: Database
    user: UUID
    memory: RouteMemory = field(default_factory=RouteMemory)
    places: PlaceMemory = field(default_factory=PlaceMemory)
    now: datetime = NOW

    @asynccontextmanager
    async def _travel(self) -> AsyncIterator[Travel]:
        async with self.database.transaction(user_id=self.user) as session:
            yield Travel(session, self.jess.secrets, self.memory, self.places, self.now)

    async def time(self, trip: Trip, mode: TravelMode) -> TravelTime | Unknown:
        async with self._travel() as travel:
            return await travel_time(travel, trip, mode)

    async def choose(self, trip: Trip, minutes: int | None = None) -> Choice | Unknown:
        async with self._travel() as travel:
            return await choose_mode(travel, trip, None if minutes is None else timedelta(minutes=minutes))

    async def change(self, **rules: str | int) -> dict[str, Any]:
        done = await self.jess.api.patch("/api/travel-rules", headers=write_headers(), json=rules)
        assert done.status_code == 200, done.text
        return done.json()

    @property
    def lasts(self) -> dict[str, int | None]:
        return self.jess.google.maps.routes.lasts

    @property
    def asked(self) -> list[str]:
        return [each["travelMode"] for each in self.jess.google.maps.routes.asked]


@pytest.fixture
async def without_key(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> AsyncIterator[Traveller]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield Traveller(jess, database, user_id)


@pytest.fixture
async def you(without_key: Traveller) -> Traveller:
    """With a key and a home."""
    assert (await _give_key(without_key.jess)).status_code == 200
    await _live_at(without_key.jess, HOME)
    without_key.jess.google.maps.routes.asked.clear()
    return without_key


def _to(destination: Position | None, origin: Position | None = AT_HOME, when: Moment = TOMORROW) -> Trip:
    return Trip(origin, destination, when)


async def test_each_mode_has_its_time_and_its_buffer(you: Traveller) -> None:
    await you.change(taxi_pickup_minutes=12)
    times = [await you.time(_to(NEAR), mode) for mode in TravelMode]
    minutes = {
        each.mode: (each.route.total_seconds() / 60, each.buffer.total_seconds() / 60)
        for each in times
        if isinstance(each, TravelTime)
    }
    assert minutes == {"bike": (15, 5), "transit": (25, 0), "driving": (10, 0), "walking": (40, 0), "taxi": (10, 12)}


@pytest.mark.parametrize("arriving", [True, False])
async def test_public_transport_counts_the_wait(you: Traveller, arriving: bool) -> None:  # noqa: FBT001
    you.jess.google.maps.routes.waits = 420
    time = await you.time(_to(NEAR, when=replace(TOMORROW, arriving=arriving)), TravelMode.TRANSIT)
    assert isinstance(time, TravelTime)
    assert time.route == timedelta(seconds=1500 + 420)


async def test_the_same_trip_asked_twice_calls_google_once_for_a_few_minutes(you: Traveller) -> None:
    trip, later = _to(NEAR), _to(NEAR, when=Moment(TOMORROW.at + timedelta(hours=3)))
    first = await asyncio.gather(you.time(trip, TravelMode.DRIVING), you.time(trip, TravelMode.DRIVING))
    assert first[0] == first[1]
    await you.time(trip, TravelMode.TAXI)  # the same drive
    assert you.asked == ["DRIVE"]

    # The time of day matters by car, not by bike
    for each in (trip, later):
        await you.time(each, TravelMode.DRIVING)
        await you.time(each, TravelMode.BIKE)
    assert you.asked == ["DRIVE", "BICYCLE", "DRIVE"]
    await you.time(replace(trip, origin=NEAR, destination=AT_HOME), TravelMode.BIKE)
    assert len(you.asked) == 4

    you.now += KEPT
    await you.time(trip, TravelMode.DRIVING)
    assert len(you.asked) == 5


async def test_a_failure_is_not_kept(you: Traveller) -> None:
    you.jess.google.maps.unreachable = True
    assert await you.time(_to(NEAR), TravelMode.BIKE) == Unknown(WhyUnknown.NO_ANSWER)
    you.jess.google.maps.unreachable = False
    assert isinstance(await you.time(_to(NEAR), TravelMode.BIKE), TravelTime)


@pytest.mark.parametrize(
    ("trip", "minutes", "lasts", "chosen"),
    [
        (_to(ACROSS_TOWN), None, {}, ("bike", "in_your_city", None, True)),
        (_to(ACROSS_TOWN), 20, {}, ("bike", "in_your_city", None, True)),
        (_to(FAR), None, {}, ("transit", "too_far", None, True)),
        (_to(NEXT_TO_ELSEWHERE, ELSEWHERE), None, {}, ("transit", "outside_your_city", None, True)),
        # The bike, with its parking, is a minute late: public transport, then on foot when near, then a taxi
        (_to(ACROSS_TOWN), 19, {"TRANSIT": 1000}, ("transit", "usual_too_slow", "bike", True)),
        (_to(NEAR), 19, {"WALK": 1000}, ("walking", "usual_too_slow", "bike", True)),
        (_to(ACROSS_TOWN), 19, {"WALK": 1000, "DRIVE": 500}, ("taxi", "usual_too_slow", "bike", True)),
        (_to(FAR), 24, {}, ("taxi", "usual_too_slow", "transit", True)),
        (_to(FAR), None, {"TRANSIT": None}, ("taxi", "usual_has_no_route", "transit", True)),
        # Nothing does: a taxi wouldn't help
        (_to(ACROSS_TOWN), 5, {}, ("bike", "in_your_city", None, False)),
        (_to(FAR), 5, {"TRANSIT": None}, ("taxi", "usual_has_no_route", "transit", False)),
    ],
)
async def test_the_rules_choose_the_way_and_say_why(
    you: Traveller,
    trip: Trip,
    minutes: int | None,
    lasts: dict[str, int | None],
    chosen: tuple[str, str, str | None, bool],
) -> None:
    you.lasts.update(lasts)
    choice = await you.choose(trip, minutes)
    assert isinstance(choice, Choice)
    assert (choice.time.mode, choice.reason, choice.instead_of, choice.in_time) == chosen


async def test_your_rules_are_yours_to_change_and_undo(you: Traveller) -> None:
    async def _chosen(to: Position) -> tuple[TravelMode, ModeReason | None]:
        choice = await you.choose(_to(to))
        assert isinstance(choice, Choice)
        return choice.time.mode, choice.reason

    await you.change(city_mode="walking", away_mode="driving", city_mode_up_to_km=2)
    assert await _chosen(NEAR) == (TravelMode.WALKING, ModeReason.IN_YOUR_CITY)
    assert await _chosen(ACROSS_TOWN) == (TravelMode.DRIVING, ModeReason.TOO_FAR)
    done = await you.change(city_radius_km=1)
    assert await _chosen(NEAR) == (TravelMode.DRIVING, ModeReason.OUTSIDE_YOUR_CITY)

    undone = await you.jess.write(f"/api/activity/{done['change_set_id']}/undo")
    assert undone.status_code == 200
    assert await _chosen(NEAR) == (TravelMode.WALKING, ModeReason.IN_YOUR_CITY)


def _no_way(you: Traveller) -> None:
    you.lasts.update(dict.fromkeys(you.lasts))


def _refused(you: Traveller) -> None:
    you.jess.google.maps.refusals = {ROUTES_HOST: "BILLING_DISABLED"}


def _silent(you: Traveller) -> None:
    you.jess.google.maps.unreachable = True


def _as_it_is(_: Traveller) -> None: ...


@pytest.mark.parametrize(
    ("happens", "trip", "why"),
    [
        (_as_it_is, _to(None), WhyUnknown.NO_POSITION),
        (_as_it_is, _to(NEAR, None), WhyUnknown.NO_POSITION),
        (_as_it_is, _to(FAR, when=Moment(NOW + timedelta(days=101))), WhyUnknown.NO_TIMETABLE),
        (_refused, _to(FAR), WhyUnknown.KEY_REFUSED),
        (_silent, _to(FAR), WhyUnknown.NO_ANSWER),
        (_silent, _to(NEAR), WhyUnknown.HOME_NOT_FOUND),
        (_no_way, _to(FAR), WhyUnknown.NO_ROUTE),
    ],
)
async def test_what_is_not_known_is_said_and_never_guessed(
    you: Traveller, happens: Callable[[Traveller], None], trip: Trip, why: WhyUnknown
) -> None:
    happens(you)
    assert await you.choose(trip, 1) == Unknown(why)


async def test_a_mode_without_an_answer_is_not_passed_over(you: Traveller) -> None:
    """Public transport might have been in time: a taxi would be a guess."""
    far_ahead = Moment(NOW + timedelta(days=101))
    assert await you.choose(_to(ACROSS_TOWN, when=far_ahead), 19) == Unknown(WhyUnknown.NO_TIMETABLE)


async def test_without_a_key_or_a_home_it_is_not_known(without_key: Traveller) -> None:
    you = without_key
    assert await you.time(_to(NEAR), TravelMode.BIKE) == Unknown(WhyUnknown.NO_KEY)
    assert await you.choose(_to(NEAR)) == Unknown(WhyUnknown.NO_KEY)
    await _give_key(you.jess)
    assert await you.choose(_to(NEAR)) == Unknown(WhyUnknown.NO_HOME)
