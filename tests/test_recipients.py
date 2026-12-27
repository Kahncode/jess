"""Is it really them (D133): what is found of an address, and what a large warning does whatever your rules say."""

import json
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import PageKind
from jess.commands.effects.recipients.findings import Found
from jess.commands.people.addresses import AddAddress, ClaimAddress
from jess.commands.people.persons import AddPerson
from jess.db.database import Database
from jess.db.effect_models import ApprovalGrant
from jess.db.people_models import Organisation
from jess.jobs import Work
from jess.settings import JessSettings
from tests.effect_desk import EffectDesk, verdict
from tests.fake_calendar import ME, SAM
from tests.items import run
from tests.own_events_desk import Yours, own_events_desk
from tests.recipient_desk import (
    ANNA,
    FAKE_ANNA,
    LENA,
    OLGA,
    PAUL,
    SENT,
    approval,
    email,
    fits,
    found_on,
    recipient_desk,
    sent,
)


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> EffectDesk:
    return await recipient_desk(Work(database, user_id), tmp_path)


def _no_mail(desk: EffectDesk) -> None:
    desk.domains.without_mail = {"contoso.example"}


def _new(desk: EffectDesk) -> None:
    desk.domains.registered = {"contoso.example": (datetime.now(UTC) - timedelta(days=12)).date()}


def _wrong_name(desk: EffectDesk) -> None:
    desk.model.answer = fits(name=False)


def _wrong_company(desk: EffectDesk) -> None:
    desk.model.answer = fits(company=False)


@pytest.mark.parametrize(
    ("address", "name", "given", "prepare", "found"),
    [
        ("anna.berg@fabrikam.example", "Anna", {}, None, Found.OTHER_ADDRESS),
        (OLGA, "Anna", {}, None, Found.OTHER_ADDRESS),
        (FAKE_ANNA, None, {}, None, Found.LOOKS_LIKE),
        ("orders@bakerry.example", None, {}, None, Found.LOOKS_LIKE),
        ("\u0430nn\u0430@bakery.example", None, {}, None, Found.LOOKS_LIKE),
        (ANNA, None, {"sender": "anna@fabrikam.example"}, None, Found.REPLY_ELSEWHERE),
        ("paul.berg.contoso@gmail.com", "Paul Berg", {}, None, Found.FREE_MAILBOX),
        ("lena@f\u0430brikam.example", None, {}, None, Found.MIXED_SCRIPTS),
        (PAUL, "Paul Berg", {}, _no_mail, Found.NO_MAIL),
        (PAUL, "Paul Berg", {}, _new, Found.NEW_DOMAIN),
        (PAUL, "Paul Berg", {}, _wrong_name, Found.WRONG_NAME),
        (PAUL, "Paul Berg", {}, _wrong_company, Found.WRONG_COMPANY),
    ],
)
async def test_a_large_warning_asks_whatever_you_allowed(  # noqa: PLR0913, PLR0917 - a case's parts
    desk: EffectDesk,
    address: str,
    name: str | None,
    given: dict[str, Any],
    prepare: Callable[[EffectDesk], None] | None,
    found: Found,
) -> None:
    """Each alone, over a rule that names the address, though a model says the rest fits: it takes no finding away."""
    if prepare is not None:
        prepare(desk)
    await desk.allow(address, action=SENT)

    async with desk.run("chat") as held:
        acted = await desk.want(held, sent(desk, address, name, **given))

    assert (acted.state, desk.things.moves, await desk.effects()) == ("asked", [], [])
    assert acted.card is not None
    assert await found_on(desk, acted.card) - {Found.FIRST_TIME} == {found}
    payload = approval(acted.card)
    assert payload.large_warning is not None
    assert payload.tick is None


async def test_a_new_address_with_nothing_wrong_is_a_plain_line_and_follows_your_rules(desk: EffectDesk) -> None:
    card = await desk.asked(sent(desk, LENA, "Lena Holm"))
    payload = approval(card)
    assert (payload.large_warning, payload.warning) == (None, None)
    assert payload.tick == f"Don't ask again to email Lena Holm ({LENA})"
    assert payload.facts[0].note == "You've never written to this address."

    await desk.allow(LENA, action=SENT)
    desk.model.answers = [fits(), verdict()]
    async with desk.run("chat") as held:
        acted = await desk.want(held, sent(desk, LENA, "Lena Holm", to="Friday"))
    assert acted.state == "done"
    (row,) = await desk.effects()
    assert [each["found"] for each in row.recipient_findings] == [["first_time"]]


async def test_what_the_card_said_is_kept_with_your_yes_and_the_effect(desk: EffectDesk) -> None:
    card = await desk.asked(sent(desk, FAKE_ANNA, "Anna"))
    warning = approval(card).large_warning
    assert warning is not None
    assert (warning.wrong, warning.usual_label) == ("This isn't Anna's usual address", "Send to the usual address")
    shown = [[(each.text, each.differs) for each in one.value] for one in warning.compare]
    assert shown == [
        [("anna", False), ("@", False), ("bake", False), ("rr", True), ("y.example", False)],
        [("anna", False), ("@", False), ("bake", False), ("r", True), ("y.example", False)],
    ]

    await desk.answer(card)
    row = await desk.carry_out()

    async with desk.work.transaction() as session:
        (grant,) = (await session.execute(select(ApprovalGrant.recipient_findings))).scalars()
    assert (row.state, row.recipients) == ("done", [FAKE_ANNA])
    assert row.recipient_findings == grant
    assert (grant[0]["usual"], grant[0]["found"]) == (ANNA, ["looks_like", "first_time"])


async def test_the_usual_address_is_another_action_checked_again(desk: EffectDesk) -> None:
    card = await desk.asked(sent(desk, FAKE_ANNA, "Anna"))
    await desk.answer(card, to_usual=True)
    row = await desk.carry_out()
    assert (row.state, row.recipients, row.recipient_findings) == ("done", [ANNA], [])

    # What only that address has wrong is on a card of its own
    again = await desk.asked(sent(desk, FAKE_ANNA, "Anna", to="Friday"))
    await desk.answer(again, to_usual=True)
    await desk.write("DELETE FROM contact_addresses WHERE person_id IS NOT NULL")
    desk.domains.without_mail = {"bakery.example"}
    row = await desk.carry_out()
    (new,) = await desk.open_cards()
    assert (row.state, desk.things.moves) == ("asked_again", ["Thursday"])
    assert new["payload"]["facts"][0]["value"] == ANNA
    assert new["payload"]["large_warning"] is not None


async def test_only_a_domain_leaves_and_the_model_gets_four_things(desk: EffectDesk) -> None:
    await desk.asked(sent(desk, "paul.berg@mail.contoso.example", "Paul Berg", words="The secret plan"))

    assert desk.domains.names == {"contoso.example"}
    asked = " ".join(f"{each.url} {each.headers} {each.content!r}" for each in desk.domains.asked)
    assert "paul" not in asked.lower()
    (said,) = [json.loads(each.content)["messages"] for each in desk.model.calls]
    lines = [line.partition(":")[0] for line in said[-1]["content"].splitlines()]
    assert lines == ["Name", "Company", "The company's domain", "Address"]


async def test_what_does_not_answer_is_said_to_be_unchecked(desk: EffectDesk) -> None:
    desk.domains.registered = None
    desk.model.answer = 500

    payload = approval(await desk.asked(sent(desk, PAUL, "Paul Berg")))

    assert payload.large_warning is None
    note = payload.facts[0].note or ""
    for each in ("Couldn't check", "gets mail", "how old", "fits"):
        assert each in note


@pytest.mark.parametrize(
    "address", ["άννα@φούρνος.example", "анна@пекарня.example", "jürgen@bäckerei.example", "анна@bakery.example"]
)
async def test_an_address_in_other_letters_is_fine_once_known(desk: EffectDesk, address: str) -> None:
    async with desk.work.transaction() as session:
        person = (await run(session, AddPerson(name="Ioanna"))).id
        await run(session, AddAddress(person_id=person, new=email(address)))

    card = await desk.asked(sent(desk, address, "Ioanna"))

    assert await found_on(desk, card) == set()
    assert desk.domains.asked == []


async def test_a_claimed_address_is_compared_with_those_of_whom_it_is_said_to_be(desk: EffectDesk) -> None:
    other = "anna@fabrikam.example"
    async with desk.work.transaction() as session:
        person = (await run(session, AddPerson(name="Tom"))).id
        await run(session, AddAddress(person_id=person, new=email("tom@fabrikam.example")))
        await run(session, ClaimAddress(person_id=person, new=email(other), claimed_by="an email"))

    warning = approval(await desk.asked(sent(desk, other))).large_warning

    assert warning is not None
    assert warning.wrong == "This isn't Tom's usual address"


@pytest.mark.parametrize(
    ("address", "found"),
    [
        ("contoso.billing@gmail.com", {Found.OTHER_ADDRESS, Found.FREE_MAILBOX, Found.FIRST_TIME}),
        ("billing@fabrikam.example", {Found.OTHER_ADDRESS, Found.FIRST_TIME}),
        # Confirmed, but of another company
        ("info@fabrikam.example", {Found.OTHER_ADDRESS}),
        ("billing@contoso.example", set()),
        # Of someone there
        (OLGA, set()),
    ],
)
async def test_a_company_is_known_by_its_name(desk: EffectDesk, address: str, found: set[Found]) -> None:
    async with desk.work.transaction() as session:
        await run(session, CreatePage(kind=PageKind.COMPANY, name="Fabrikam", text="A supplier."))
    async with desk.work.transaction() as session:
        for name, own in (("Contoso", "billing@contoso.example"), ("Fabrikam", "info@fabrikam.example")):
            company = (await session.execute(select(Organisation.id).where(Organisation.name == name))).scalar_one()
            await run(session, AddAddress(company_id=company, new=email(own)))

    card = await desk.asked(sent(desk, address, "Contoso"))

    assert await found_on(desk, card) == found
    warning = approval(card).large_warning
    assert (warning.wrong if warning else None) == ("This isn't Contoso's usual address" if found else None)


async def test_a_free_mailbox_is_not_a_company_known_by_its_people_alone(desk: EffectDesk) -> None:
    card = await desk.asked(sent(desk, "contoso.billing@gmail.com", "Contoso"))
    assert await found_on(desk, card) == {Found.FREE_MAILBOX, Found.FIRST_TIME}


async def test_an_address_like_someone_elses_names_the_one_it_looks_like(desk: EffectDesk) -> None:
    card = await desk.asked(sent(desk, "olgaa@contoso.example", "Anna"))

    warning = approval(card).large_warning
    assert warning is not None
    assert await found_on(desk, card) == {Found.OTHER_ADDRESS, Found.LOOKS_LIKE, Found.FIRST_TIME}
    assert "".join(each.text for each in warning.compare[1].value) == ANNA
    assert OLGA in warning.why
    assert "One letter" not in warning.why


@pytest.mark.parametrize("length", [1, 200])
async def test_many_addresses_that_look_wrong_fit_on_one_card(desk: EffectDesk, length: int) -> None:
    guests = tuple(f"{at:02}{'x' * length}@bakerry.example" for at in range(40))

    payload = approval(await desk.asked(desk.move(guests=guests)))

    assert payload.large_warning is not None
    shown = [each for each in guests if each in (payload.warning or "")]
    assert shown
    # One is in the large warning
    assert f"{len(guests) - 1 - len(shown)} more addresses" in (payload.warning or "")


@pytest.fixture
async def yours(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Yours]:
    async with own_events_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_the_guests_of_an_event_are_checked_by_the_name_google_gives_them(yours: Yours) -> None:
    async with yours.effects.work.transaction() as session:
        for name, address in (("Anna", ANNA), ("Sam", SAM)):
            person = (await run(session, AddPerson(name=name))).id
            await run(session, AddAddress(person_id=person, new=email(address)))
    stranger = {"email": "anna@fabrikam.example", "displayName": "Anna"}
    yours.put(attendees=[{"email": ME}, {"email": SAM, "displayName": "Sam"}, stranger])
    for guest in (SAM, stranger["email"]):
        await yours.allow("calendar.move_with_guests", guest)

    asked = await yours.move()

    assert (asked.content["state"], yours.sent) == ("asked", [])
    (card,) = await yours.effects.open_cards()
    warning = card["payload"]["large_warning"]
    assert warning["wrong"] == "This isn't Anna's usual address"
    # Jess never changes who is invited, so there is no other address to offer
    assert (warning["usual_label"], card["payload"]["yes_label"]) == (None, "Move it anyway")
