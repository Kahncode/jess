"""Trips found in your calendar (features §7b): what is one, one card for each, and a flight that moves."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.items.common import Preset
from jess.commands.items.create import CreateItem
from jess.commands.trips.projects import project_for
from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_calendar import ME
from tests.items import run
from tests.mail_sorting_desk import sorting_mail
from tests.trips_desk import LISBON, PARIS, TripsDesk, trip


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[TripsDesk]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as mail:
        yield await TripsDesk(mail).start(monkeypatch)


async def fly(desk: TripsDesk) -> None:
    """To Lisbon and back, four nights later."""
    await desk.put("Flight to Lisbon", desk.at(10, 9), desk.at(10, 12))
    await desk.put("Flight to Paris", desk.at(14, 18), desk.at(14, 21))


async def test_a_flight_and_its_return_raise_one_card_and_nothing_moves_before_the_yes(desk: TripsDesk) -> None:
    await fly(desk)
    await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "returns"))
    # Nothing is new: no model is asked
    await desk.look()

    (card,) = await desk.mail.cards("trips.found")
    days = f"{desk.day(10):%a %d/%m} to {desk.day(14):%a %d/%m}"
    assert card["payload"]["title"] == f"You're in Lisbon {days}: plan in its time?"
    noon_there = desk.at(12, 12, LISBON)
    assert (await desk.trips(), await desk.zone(noon_there)) == ([], "13:00")

    await desk.mail.answer(card, option="there")
    (kept,) = await desk.trips()
    assert (kept["starts_at"], kept["ends_at"], kept["home_time"]) == (desk.at(10, 9), desk.at(14, 21), False)
    assert await desk.zone(noon_there) == "12:00"
    await desk.look()
    assert await desk.mail.cards("trips.found") == []


async def test_home_time_is_kept_when_you_say_so(desk: TripsDesk) -> None:
    await fly(desk)
    await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "returns"))
    (card,) = await desk.mail.cards("trips.found")
    await desk.mail.answer(card, option="home_time")
    assert [each["place"] for each in await desk.trips()] == ["Lisbon"]
    assert await desk.zone(desk.at(12, 12, PARIS)) == "12:00"


async def test_a_day_trip_is_no_trip_whatever_the_model_says(desk: TripsDesk) -> None:
    await desk.put("Train to Lille", desk.at(10, 7), desk.at(10, 8))
    await desk.put("Train to Paris", desk.at(10, 20), desk.at(10, 21))
    await desk.look(trip("Lille", "Europe/Paris", (desk.day(10), desk.day(10)), "goes", "returns"))
    assert await desk.mail.cards("trips.found") == []


async def test_two_nights_in_a_hotel_at_homes_time_are_a_trip(desk: TripsDesk) -> None:
    await desk.put("Hotel des Exemples", desk.day(10), desk.day(12), location="1 rue de l'Exemple, Lyon")
    await desk.look(trip("Lyon", "Europe/Paris", (desk.day(10), desk.day(11)), "stays"))
    (card,) = await desk.mail.cards("trips.found")
    assert [each["key"] for each in card["payload"]["options"]] == ["there", "not_going"]
    await desk.mail.answer(card, option="there")
    (kept,) = await desk.trips()
    assert (kept["place"], kept["base_address"]) == ("Lyon", "1 rue de l'Exemple, Lyon")


async def test_a_flight_that_moves_moves_the_trip_and_says_so(desk: TripsDesk) -> None:
    await fly(desk)
    await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "returns"))
    (card,) = await desk.mail.cards("trips.found")
    await desk.mail.answer(card, option="there")

    await desk.put("Flight to Paris", desk.at(15, 18), desk.at(15, 21))
    assert [each["ends_at"] for each in await desk.trips()] == [desk.at(15, 21)]
    (told,) = await desk.mail.cards("trips.moved")
    await desk.mail.answer(told, option="back")
    assert [each["ends_at"] for each in await desk.trips()] == [desk.at(14, 21)]
    # Put back, it stays so while the calendar says the same
    await desk.sync()
    assert [each["ends_at"] for each in await desk.trips()] == [desk.at(14, 21)]


async def test_a_trip_gone_from_the_calendar_is_asked_about_and_stays_until_then(desk: TripsDesk) -> None:
    await fly(desk)
    await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "returns"))
    (card,) = await desk.mail.cards("trips.found")
    await desk.mail.answer(card, option="there")
    for name in ("Flight to Lisbon", "Flight to Paris"):
        desk.mail.jess.google.events.delete(ME, name)
    await desk.sync()
    (off,) = await desk.mail.cards("trips.off")
    assert len(await desk.trips()) == 1
    await desk.mail.answer(off, option="gone")
    assert await desk.trips() == []


async def test_a_trip_whose_hotel_is_replaced_before_you_answer_is_asked_again(desk: TripsDesk) -> None:
    await fly(desk)
    await desk.put("Hotel Exemplo", desk.at(10, 15), desk.at(14, 11), location="Rua Um 1")
    found = trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "stays", "returns")
    await desk.look(found)
    desk.mail.jess.google.events.delete(ME, "Hotel Exemplo")
    await desk.put("Hotel Novo", desk.at(10, 15), desk.at(14, 11), location="Rua Dois 2")
    assert await desk.mail.cards("trips.found") == []

    await desk.look(found)
    (card,) = await desk.mail.cards("trips.found")
    await desk.mail.answer(card, option="there")
    assert [each["base_address"] for each in await desk.trips()] == ["Rua Dois 2"]


async def test_a_return_booked_anew_for_an_earlier_day_asks_and_a_hotel_within_the_trip_does_not(
    desk: TripsDesk,
) -> None:
    await fly(desk)
    await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "returns"))
    (card,) = await desk.mail.cards("trips.found")
    await desk.mail.answer(card, option="there")

    await desk.put("Hotel Exemplo", desk.at(10, 15), desk.at(11, 11))
    await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(11)), "goes", "stays"))
    assert await desk.mail.cards("trips.changed") == []

    desk.mail.jess.google.events.delete(ME, "Flight to Paris")
    await desk.put("Flight home", desk.at(12, 18), desk.at(12, 21))
    await desk.look(trip("Lisbon", "Europe/Lisbon", (desk.day(10), desk.day(12)), "goes", "stays", "returns"))
    (changed,) = await desk.mail.cards("trips.changed")
    assert [each["ends_at"] for each in await desk.trips()] == [desk.at(14, 21)]
    await desk.mail.answer(changed, option="change")
    assert [each["ends_at"] for each in await desk.trips()] == [desk.at(12, 21)]


async def test_a_place_as_long_as_it_may_be_fits_every_card(desk: TripsDesk) -> None:
    await fly(desk)
    await desk.look(trip("L" * 80, "Europe/Lisbon", (desk.day(10), desk.day(14)), "goes", "returns"))
    (card,) = await desk.mail.cards("trips.found")
    await desk.mail.answer(card, option="there")
    await desk.put("Flight to Paris", desk.at(15, 18), desk.at(15, 21))
    assert len(await desk.mail.cards("trips.moved")) == 1


@pytest.mark.parametrize(
    ("place", "title"),
    [
        ("Aix-en-Provence", "Aix-en-Provence weekend"),
        ("L'Aquila", "Spring in L\u2019Aquila"),
    ],
)
async def test_the_project_you_have_for_a_place_is_known_by_its_whole_words(
    desk: TripsDesk, place: str, title: str
) -> None:
    async with desk.mail.session() as session:
        made = await run(session, CreateItem(title=title, preset=Preset.PROJECT, space_id=desk.mail.jess.space))
        found = await project_for(session, place)
    assert found == (made.id, title)
