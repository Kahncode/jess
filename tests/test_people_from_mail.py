"""The people you wrote to (features §16c, D146; tech §1.5): added from what you sent, once each, known unless doubtful."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import func, select

from jess.commands.layer import Actor, execute
from jess.commands.people import looking_back
from jess.commands.people.addresses import ClaimAddress, NewAddress, Whose
from jess.commands.people.from_mail import AddWritten, Written
from jess.commands.people.looking_back import look_further, queue_looking_back
from jess.commands.people.views import Channel
from jess.db.database import Database
from jess.db.model_models import CostEntry
from jess.db.people_models import Person
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, files, ok
from tests.conftest import ScratchDatabase, write_headers
from tests.items import is_known
from tests.mail_desk import ACCOUNT, MailDesk, mail_desk

MARTA, FAKE = "marta@contoso.example", "marta@contos0.example"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[MailDesk]:
    async with mail_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


def write_to(desk: MailDesk, to: str, days_ago: int, **more: Any) -> str:  # noqa: ANN401
    """You sent an email. Looking back starts from the database's now, so they are placed from the real one."""
    headers = {"From": "alex.example@gmail.com", "To": to} | more.pop("headers", {})
    at = datetime.now(UTC) - timedelta(days=days_ago)
    return desk.box.receive(labels=("SENT",), at=at, headers=headers, **more)


async def write(desk: MailDesk, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
    return ok(await desk.jess.api.request(method, f"/api{route}", json=body, headers=write_headers()))


async def look(desk: MailDesk, back: str | None = None) -> dict[str, Any]:
    """Look back to the end, job after job. How it went."""
    if back is not None:
        await write(desk, "PUT", f"/connections/{desk.account}/people", back=back)
    (seen,) = ok(await desk.jess.api.get("/api/people/looking-back"))
    for _ in range(20):
        if seen["state"] == "done":
            break
        async with desk.session() as session:
            await look_further(session, desk.jess.secrets, desk.account, datetime.now(UTC))
        (seen,) = ok(await desk.jess.api.get("/api/people/looking-back"))
    assert seen["state"] == "done"
    return seen


async def people(desk: MailDesk) -> dict[str, list[tuple[str, bool]]]:
    """Each one's addresses, with whether it is known."""
    found = ok(await desk.jess.api.get("/api/people"))
    return {each["name"]: [(one["address"], one["claimed_by"] is None) for one in each["addresses"]] for each in found}


async def test_looking_back_adds_who_you_wrote_to_as_far_as_chosen_with_no_model_and_no_text(desk: MailDesk) -> None:
    write_to(desk, "Marta Silva <Marta@Contoso.example>, alex.example@gmail.com", 10, text="the wedding is off")
    write_to(desk, "marta@contoso.example", 20, headers={"Cc": "Tom é <tom@fabrikam.example>"})
    write_to(desk, "news@letters.example, no-reply@shop.example", 30)
    write_to(desk, "team@groups.example", 30)
    write_to(desk, "Ana <ana@northwind.example>", 200)
    write_to(desk, "old@northwind.example", 900)
    unsubscribe = {"List-Unsubscribe": "<https://letters.example/out>"}
    desk.box.receive(sender="News <news@letters.example>", headers=unsubscribe)
    desk.box.receive(sender="Lee <lee@elsewhere.example>", headers={"List-Id": "<team.groups.example>"})
    desk.jess.google.requests.clear()

    assert await people(desk) == {}
    seen = await look(desk, "three_months")

    recent = {"Marta Silva": [(MARTA, True)], "Tom é": [("tom@fabrikam.example", True)]}
    assert await people(desk) == recent
    assert (seen["people"], seen["emails"]) == (2, 4)
    assert (await look(desk, "year"))["people"] == 3
    assert await people(desk) == recent | {"Ana": [("ana@northwind.example", True)]}
    assert (await look(desk, "everything"))["people"] == 4
    # Less far takes nobody away
    await look(desk, "none")
    assert len(await people(desk)) == 4

    read = [each.url.params for each in desk.jess.google.requests if "/messages/" in each.url.path]
    # Its labels, then its headers: never the text, nor the beginning of it
    assert {each["format"] for each in read} == {"minimal", "metadata"}
    assert not any("snippet" in each["fields"] for each in read)
    async with desk.session() as session:
        assert (await session.execute(select(func.count()).select_from(CostEntry))).scalar_one() == 0


async def test_looking_back_in_an_empty_mailbox_ends_with_nobody(desk: MailDesk) -> None:
    seen = await look(desk, "year")

    assert (seen["people"], seen["emails"], seen["problem"]) == (0, 0, None)


async def test_one_cut_short_goes_on_from_there_and_adds_nobody_twice(
    desk: MailDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(looking_back, "AT_ONCE", 2)
    names = ("Ana", "Ben", "Cleo", "Dario", "Emil")
    for number in range(7):
        name = names[number % 5]
        write_to(desk, f"{name} <{name}@{name * 2}.example>", number + 1)
    await write(desk, "PUT", f"/connections/{desk.account}/people", back="year")

    async def cut_short() -> None:
        async with desk.session() as session:
            await look_further(session, desk.jess.secrets, desk.account, datetime.now(UTC))
            raise ConnectionResetError

    async with desk.session() as session:
        await look_further(session, desk.jess.secrets, desk.account, datetime.now(UTC))
    with pytest.raises(ConnectionResetError):
        await cut_short()
    async with desk.session() as session:
        # Left alone, the worker takes it up again
        assert await queue_looking_back(session, datetime.now(UTC) + timedelta(hours=1)) == [desk.account]
    seen = await look(desk)

    found = ok(await desk.jess.api.get("/api/people"))
    assert [each["name"] for each in found] == list(names)
    assert seen["people"] == 5
    (first, *_) = found
    history = ok(await desk.jess.api.get(f"/api/people/{first['id']}/history"))
    assert len(history["contacts"]) == 2


@pytest.mark.parametrize("at_once", [1, 100])
async def test_an_address_one_letter_from_a_known_one_waits_for_you(
    desk: MailDesk, monkeypatch: pytest.MonkeyPatch, at_once: int
) -> None:
    """Security: also when the look back finds the newer one first (tech §1.5)."""
    monkeypatch.setattr(looking_back, "AT_ONCE", at_once)
    write_to(desk, f"Marta <{MARTA}>", 40)
    write_to(desk, f"Marta <{FAKE}>", 2)

    await look(desk, "year")

    both = {each["addresses"][0]["address"]: each for each in ok(await desk.jess.api.get("/api/people"))}
    assert both.keys() == {MARTA, FAKE}
    fake, address = both[FAKE], both[FAKE]["addresses"][0]
    assert (address["claimed_by"] is None, fake["last_contact"]) == (False, None)
    known = both[MARTA]["addresses"][0]
    # Yours to confirm all the same: the app never says you did
    assert (known["claimed_by"], known["by_mail"], known["said_on"]) == (None, True, None)
    assert address["said_on"] is not None
    async with desk.session() as session:
        assert not await is_known(session, Whose(person_id=UUID(fake["id"])), Channel.EMAIL, FAKE)

    await write(desk, "POST", f"/addresses/{address['id']}/confirm")
    assert (await write(desk, "POST", f"/addresses/{known['id']}/confirm"))["value"]["by_mail"] is False

    async with desk.session() as session:
        assert await is_known(session, Whose(person_id=UUID(fake["id"])), Channel.EMAIL, FAKE)
    assert ok(await desk.jess.api.get(f"/api/people/{fake['id']}"))["last_contact"] is not None


async def test_the_one_you_wrote_to_first_is_known_however_the_emails_are_split(
    desk: MailDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Security: Marta, known already, is found again further back, in the same job as the one that looks like her."""
    monkeypatch.setattr(looking_back, "AT_ONCE", 4)
    for days_ago, address in ((5, MARTA), (6, "a@northwind.example"), (7, "b@fabrikam.example"), (8, "c@home.example")):
        write_to(desk, address, days_ago)
    write_to(desk, FAKE, 20)
    write_to(desk, MARTA, 40)

    await look(desk, "year")

    known = dict(address for addresses in (await people(desk)).values() for address in addresses)
    assert (known[MARTA], known[FAKE]) == (True, False)


async def test_a_doubted_address_makes_nobody_else_at_its_domain_known(
    desk: MailDesk, database: Database, user_id: UUID
) -> None:
    """Security: its domain is no longer one where you know someone."""
    write_to(desk, "eve@contos0.example", 5)
    await look(desk, "year")
    at = datetime.now(UTC) - timedelta(days=30)
    older = Written(address=MARTA, at=at)
    between = Written(address="robert@contos0.example", at=at + timedelta(days=10))

    async with database.transaction(user_id=user_id) as session:
        await execute(session, AddWritten(people=(older, between)), actor=Actor.JESS)

    known = dict(address for addresses in (await people(desk)).values() for address in addresses)
    assert known == {MARTA: True, "eve@contos0.example": False, between.address: False}


async def test_writing_to_a_claimed_address_never_makes_it_that_persons(desk: MailDesk) -> None:
    """Security: someone said it is Marta's, you answered them, and it still isn't hers."""
    marta = (await write(desk, "POST", "/people", name="Marta"))["value"]["id"]
    claimed = NewAddress(channel=Channel.EMAIL, address="new@elsewhere.example")
    async with desk.session() as session:
        claim = ClaimAddress(person_id=UUID(marta), new=claimed, claimed_by="an email from someone")
        await execute(session, claim, actor=Actor.JESS)
    write_to(desk, "Marta <new@elsewhere.example>", 2)

    await look(desk, "year")

    async with desk.session() as session:
        assert not await is_known(session, Whose(person_id=UUID(marta)), Channel.EMAIL, claimed.address)
    found = ok(await desk.jess.api.get("/api/people"))
    assert sorted(each["last_contact"] is not None for each in found) == [False, True]


async def test_two_of_one_name_are_joined_by_your_contacts_or_by_you_alone(desk: MailDesk) -> None:
    work, home, other = "sam@fabrikam.example", "sam.lee@home.example", "sam@northwind.example"
    emails = [{"value": work}, {"value": home}]
    desk.jess.google.accounts[ACCOUNT].put_contact(
        "c1", {"names": [{"displayName": "Sam Lee"}], "emailAddresses": emails}
    )
    for days_ago, address in enumerate((work, home, other), start=1):
        write_to(desk, f"Sam Lee <{address}>", days_ago)

    await look(desk, "three_months")

    found = {len(each["addresses"]): each for each in ok(await desk.jess.api.get("/api/people"))}
    assert found.keys() == {1, 2}
    assert {each["address"] for each in found[2]["addresses"]} == {work, home}

    sam, alone = found[2]["id"], found[1]["id"]
    joined = await write(desk, "POST", f"/people/{sam}/join", other_id=alone)

    (one,) = ok(await desk.jess.api.get("/api/people"))
    assert {each["address"] for each in one["addresses"]} == {work, home, other}
    assert len(ok(await desk.jess.api.get(f"/api/people/{sam}/history"))["contacts"]) == 3
    await write(desk, "POST", f"/activity/{joined['change_set_id']}/undo")
    assert {each["id"]: each for each in ok(await desk.jess.api.get("/api/people"))} == {
        each["id"]: each for each in found.values()
    }


async def test_new_mail_adds_who_you_write_to_only_once_you_chose(desk: MailDesk) -> None:
    write_to(desk, "Early <early@contoso.example>", 1)
    await desk.read(datetime.now(UTC))
    assert await people(desk) == {}

    await look(desk, "none")
    write_to(desk, "Late <late@fabrikam.example>", -1)
    desk.box.receive(sender="Late <late@fabrikam.example>", at=datetime.now(UTC) + timedelta(days=1, hours=2))
    desk.box.receive(sender="Stranger <lee@elsewhere.example>", at=datetime.now(UTC) + timedelta(days=1))
    await desk.read(datetime.now(UTC) + timedelta(days=2))

    (late,) = ok(await desk.jess.api.get("/api/people"))
    assert late["name"] == "Late"
    history = ok(await desk.jess.api.get(f"/api/people/{late['id']}/history"))
    assert [each["direction"] for each in history["contacts"]] == ["received", "sent"]


async def test_adding_500_people_makes_no_page(database: Database, user_id: UUID, data: Path) -> None:
    at = datetime(2026, 11, 3, 9, tzinfo=UTC)
    # Names of one word each, far enough apart to be nobody else's
    written = tuple(Written(address=f"p{n:03}@d{n:03}{n:03}.example", name=f"Person {n}", at=at) for n in range(500))
    async with database.transaction(user_id=user_id) as session:
        await execute(session, AddWritten(people=written), actor=Actor.JESS)
        assert (await session.execute(select(func.count()).select_from(Person))).scalar_one() == 500
    assert files(data) == {}
