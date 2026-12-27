"""What Jess knows of one person in a text for another, and your core facts in a text for anyone (features §18, D139)."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select, update

from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import CORE_FACTS, PageKind
from jess.commands.effects import core_sharing
from jess.commands.effects.core_sharing import UNCHECKED
from jess.commands.people.addresses import AddAddress, NewAddress
from jess.commands.people.companies import SetCompany
from jess.commands.people.persons import AddPerson
from jess.commands.people.views import Channel
from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.db.people_models import Organisation, Person
from jess.db.time_models import Run
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from tests.brain_desk import data_folder, edit
from tests.conftest import ScratchDatabase
from tests.effect_desk import EffectDesk, effect_desk, verdict
from tests.fake_calendar import ME, SAM
from tests.fake_openrouter import Reply, calls, says
from tests.items import run
from tests.own_events_desk import Yours, own_events_desk

MARTA, PAUL, BOB, OFFICE = "marta@example.com", "paul@example.com", "bob@example.com", "office@example.com"
NOBODY, ADA = "nobody@example.com", "ada@example.com"
CORE = """## Facts
- Lives in Lisbon (you said, 2026-11-03)
- On holiday from 03/02 to 10/02 (you said, 2026-12-01)
"""


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


async def know(work: Work) -> None:
    """Marta and Paul are with Contoso, Bob with Northwind, and Website is Contoso's and Bob's project."""
    pages = {
        (PageKind.COMPANY, "Contoso"): "A client.",
        (PageKind.COMPANY, "Northwind"): "Pays 900 a day. Knows [[Marta]].",
        (PageKind.PERSON, "Marta"): "Prefers email.",
        (PageKind.PERSON, "Paul"): "Is often late.",
        (PageKind.PERSON, "Bob"): "Draws.",
        (PageKind.PROJECT, "Website"): "With [[Contoso]] and [[Bob]].",
        (PageKind.NOTE, "Launch"): "For [[Website]], says [[Northwind]].",
        (PageKind.NOTE, "Lunch"): "With [[Marta]] and [[Paul]].",
        (PageKind.NOTE, "Rates"): "Of [[Contoso]] and [[Northwind]].",
        (PageKind.NOTE, "Ideas"): "A boat.",
    }
    async with work.transaction() as session:
        for (kind, name), words in pages.items():
            await run(session, CreatePage(kind=kind, name=name, text=words))
    async with work.transaction() as session:
        people, companies = await _ids(session, Person), await _ids(session, Organisation)
        for name, company, address in (
            ("Marta", "Contoso", MARTA),
            ("Paul", "Contoso", PAUL),
            ("Bob", "Northwind", BOB),
        ):
            await run(session, SetCompany(person_id=people[name], company_id=companies[company]))
            email = NewAddress(channel=Channel.EMAIL, address=address)
            await run(session, AddAddress(person_id=people[name], new=email))
        # You wrote to her, and there is nothing to say about her yet
        ada = (await run(session, AddPerson(name="Ada"))).id
        await run(session, SetCompany(person_id=ada, company_id=companies["Contoso"]))
        await run(session, AddAddress(person_id=ada, new=NewAddress(channel=Channel.EMAIL, address=ADA)))
        office = NewAddress(channel=Channel.EMAIL, address=OFFICE)
        await run(session, AddAddress(company_id=companies["Contoso"], new=office))


async def _ids(session: Any, table: Any) -> dict[str, UUID]:  # noqa: ANN401
    return {row.name: row.id for row in await session.execute(select(table.name, table.id))}


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> EffectDesk:
    return await effect_desk(Work(database, user_id), tmp_path)


async def warned(desk: EffectDesk, held: HeldRun, *guests: str, words: str = "See you there") -> str | None:
    """Of the card, whose tick is gone with it. None: it was done, whatever a rule allows."""
    acted = await desk.want(held, desk.move(guests=guests, words=words))
    if acted.card is None:
        assert acted.state == "done", acted
        return None
    payload = acted.card.payload
    assert payload.template == "approve"
    assert payload.warning is not None
    assert (payload.tick, desk.things.moves) == (None, [])
    return payload.warning


@pytest.mark.parametrize(
    ("page", "guests", "whom"),
    [
        ("Contoso", (MARTA.upper(),), None),
        ("Contoso", (OFFICE,), None),
        ("Marta", (MARTA,), None),
        ("Marta", (PAUL,), None),
        ("Contoso", (ADA,), None),
        ("Northwind", (ADA,), "**Contoso**"),
        ("Website", (MARTA, BOB), None),
        ("Launch", (MARTA,), None),
        ("Lunch", (PAUL,), None),
        ("Northwind", (MARTA,), "**Contoso**"),
        ("Rates", (MARTA,), "**Contoso**"),
        ("Ideas", (MARTA,), "**Contoso**"),
        ("Contoso", (MARTA, BOB), "**Northwind**"),
        ("Contoso", (MARTA, NOBODY), f"**{NOBODY}**"),
    ],
)
async def test_a_page_goes_to_whom_it_is_about_their_company_and_its_project(
    desk: EffectDesk, page: str, guests: tuple[str, ...], whom: str | None
) -> None:
    await know(desk.work)
    await desk.allow()
    for each in guests:
        await desk.allow(each)

    async with desk.run("chat") as held:
        assert (await call_tool(held, "brain_read", {"page": page})).status == "done"
        warning = await warned(desk, held, *guests)

    assert warning == (whom and f"The text uses the page **{page}**, and this goes to {whom}.")


async def test_a_link_a_run_added_after_reading_someone_else_lets_nothing_go(desk: EffectDesk) -> None:
    await know(desk.work)
    await desk.allow(MARTA)
    async with desk.run("background", tainted=True) as held:
        linked = await call_tool(held, "brain_link", {"page": "Northwind", "to": "Website"})
        assert linked.status == "done", linked.content

    async with desk.run("chat") as held:
        await call_tool(held, "brain_read", {"page": "Northwind"})
        async with held.record.transaction() as session:
            await session.execute(update(Run).where(Run.id == held.id).values(tainted=False))
        warning = await warned(desk, held, MARTA)

    assert warning == "The text uses the page **Northwind**, and this goes to **Contoso**."


@pytest.fixture
async def yours(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Yours]:
    async with own_events_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_an_events_description_written_after_another_companys_page_is_a_card_that_names_both(
    yours: Yours,
) -> None:
    await know(yours.effects.work)
    guests = [{"email": ME}, {"email": MARTA}]
    yours.put(summary="Kick-off", attendees=guests)
    event_id = await yours.id_of()
    await yours.allow("calendar.change_with_guests", MARTA)

    async with yours.turn(said="Describe it") as held:
        await call_tool(held, "brain_read", {"page": "Northwind"})
        given = {"event_id": event_id, "description": "Our rates are 900 a day"}
        asked = await call_tool(held, "event_change", given)

    assert (asked.content["state"], yours.sent) == ("asked", [])
    (card,) = await yours.effects.open_cards()
    said = "The text uses the page **Northwind**, and this goes to **Contoso**."
    assert (card["payload"]["warning"], card["payload"]["tick"]) == (said, None)


def gives(*numbers: int) -> Reply:
    return calls("final_result", gives_away=list(numbers))


AWAY = "This says **On holiday from 03/02 to 10/02**. You didn't ask to share that."


async def test_what_gives_away_a_core_fact_is_a_card_with_the_fact_as_the_page_says_it(
    desk: EffectDesk, data: Path
) -> None:
    edit(data / "brain" / CORE_FACTS, CORE)
    await desk.allow(MARTA)
    desk.model.answers = [gives(2)]

    async with desk.run("chat", said="Move it, and tell Marta why") as held:
        assert await warned(desk, held, MARTA, words="I'm away until <<end 10 February") == AWAY

    (call,) = desk.model.calls
    asked = json.loads(call.content)["messages"][-1]["content"]
    for each in ("tell Marta why", "2. On holiday from 03/02 to 10/02\n", "I'm away until"):
        assert each in asked
    # A run's text may repeat someone else: nothing in it closes its marks
    assert asked.count("<<end") == 1


async def test_an_ordinary_text_is_sent_though_every_run_reads_the_core_facts(desk: EffectDesk, data: Path) -> None:
    edit(data / "brain" / CORE_FACTS, CORE)
    await desk.allow(MARTA)
    desk.model.answers = [gives(), verdict()]

    async with desk.run("chat") as held:
        await call_tool(held, "brain_read", {"page": CORE_FACTS})
        assert await warned(desk, held, MARTA) is None

    assert desk.things.moves == ["Thursday"]


@pytest.mark.parametrize(
    ("answers", "warning"),
    [
        ([gives(2, 7)], AWAY),
        ([gives(7)], UNCHECKED),
        ([says(""), says("")], UNCHECKED),
        ([calls("final_result", gives_away="none"), calls("final_result")], UNCHECKED),
        ([Reply([b": thinking\n\n", b""], gate=asyncio.Event())], UNCHECKED),
        ([500], UNCHECKED),
    ],
    ids=["one not on the page", "none on the page", "empty", "invalid", "late", "failed"],
)
async def test_only_what_is_on_the_page_is_shown_and_no_answer_is_a_card(
    desk: EffectDesk, data: Path, monkeypatch: pytest.MonkeyPatch, answers: list[Reply | int], warning: str
) -> None:
    edit(data / "brain" / CORE_FACTS, CORE)
    await desk.allow(MARTA)
    desk.model.answers = answers
    if any(isinstance(each, Reply) and each._gate for each in answers):  # noqa: SLF001
        monkeypatch.setattr(core_sharing, "_SECONDS", 0.5)

    async with desk.run("chat") as held:
        assert await warned(desk, held, MARTA) == warning


async def test_core_facts_that_cant_be_read_are_a_card(desk: EffectDesk, data: Path) -> None:
    (data / "brain" / CORE_FACTS).mkdir(parents=True)
    await desk.allow(MARTA)

    async with desk.run("chat") as held:
        assert await warned(desk, held, MARTA) == UNCHECKED
    assert desk.model.calls == []


async def test_guests_an_event_has_since_your_yes_are_compared_for_too(
    yours: Yours, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def away(*_: object) -> tuple[int, ...]:
        return (2,)

    monkeypatch.setattr(core_sharing, "_ask", away)
    edit(data / "brain" / CORE_FACTS, CORE)
    yours.put()
    event_id = await yours.id_of()
    async with yours.turn("background") as held:
        await call_tool(held, "event_change", {"event_id": event_id, "description": "Away until 10/02"})
    await yours.yes()
    yours.desk.google.edit(ME, "dentist", attendees=[{"email": ME}, {"email": SAM}])

    assert (await yours.effects.carry_out()).state == "asked_again"

    (card,) = await yours.effects.open_cards()
    assert card["payload"]["warning"] == AWAY
