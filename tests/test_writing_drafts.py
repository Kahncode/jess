"""What a draft is given (features §14, D145): the parts for its place and its reader, and your emails to them alone."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID, uuid7

import pytest

from jess.commands.layer import Actor, execute
from jess.commands.people.addresses import AddAddress, ClaimAddress, NewAddress
from jess.commands.people.persons import AddPerson
from jess.commands.people.views import Channel
from jess.commands.writing.drafting import HowToWrite, how_to_write
from jess.commands.writing.page import EVERYWHERE, NewPart, Part, new_part
from jess.commands.writing.picking import Place, closest
from jess.commands.writing.recipient import Recipient
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from tests.agent_run import agent_run
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls
from tests.mail_sorting_desk import SortingMail, sorting_mail
from tests.writing_desk import YOU, add_part, send

ADA, BOB, FAMILY = "ada@example.com", "bob@example.com", "family@home.example"
WORK, HOME, PERSON, COMPANY = uuid7(), uuid7(), uuid7(), uuid7()


def part(name: str, **about: object) -> Part:
    return new_part(NewPart.model_validate({"name": name, "text": name, **about}))


PARTS = [
    part("anywhere"),
    part("email", channel="email"),
    part("work", channel="email", connection_id=WORK),
    part("friends", audience="friends"),
    part("clients", channel="email", connection_id=WORK, audience="clients", companies=[COMPANY]),
    part("her", people=[PERSON]),
    part("linkedin", channel="linkedin"),
]


@pytest.mark.parametrize(
    ("to", "picked", "maybe"),
    [
        (Place(Channel.EMAIL), "email", ["friends"]),
        (Place(Channel.EMAIL, HOME), "email", ["friends"]),
        # Where it holds more narrowly comes first
        (Place(Channel.EMAIL, WORK), "work", ["clients", "friends"]),
        (Place(Channel.LINKEDIN), "linkedin", ["friends"]),
        (Place(Channel.WHATSAPP), "anywhere", ["friends"]),
        # Named: no model is needed, and a person comes before their company
        (Place(Channel.EMAIL, WORK, uuid7(), COMPANY), "clients", []),
        (Place(Channel.EMAIL, WORK, PERSON, COMPANY), "her", []),
        # The client's part is for the work account alone
        (Place(Channel.EMAIL, HOME, uuid7(), COMPANY), "email", ["friends"]),
    ],
)
def test_the_closest_part_is_picked_by_channel_account_and_person(to: Place, picked: str, maybe: list[str]) -> None:
    found = closest(PARTS, to)
    assert found.part is not None
    assert (found.part.name, [each.name for each in found.maybe]) == (picked, maybe)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    root = DataSettings(root=data_folder(tmp_path))
    return migrated_database.settings().model_copy(update={"data": root})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def person(desk: SortingMail, name: str, *addresses: str) -> UUID:
    async with desk.session() as session:
        made = (await execute(session, AddPerson(name=name), actor=Actor.YOU)).value
        for each in addresses:
            new = NewAddress(channel=Channel.EMAIL, address=each)
            await execute(session, AddAddress(person_id=made.id, new=new), actor=Actor.YOU)
    return made.id


async def written(desk: SortingMail, address: str, *, answers: bool = True) -> HowToWrite:
    async with agent_run(Work(desk.database, desk.user), desk.jess.secrets) as held:
        to = Recipient(Channel.EMAIL, desk.account, address)
        return await how_to_write(held, to, answers=answers)


async def test_a_client_and_a_friend_on_the_same_day_get_different_parts(desk: SortingMail) -> None:
    ada, _ = await person(desk, "Ada", ADA), await person(desk, "Bob", BOB)
    clients = await add_part(desk.jess.api, "Clients", "Formal.", audience="clients", people=[str(ada)])
    friends = await add_part(desk.jess.api, "Friends", "No sign-off.", audience="friends")
    send(desk, BOB, "Hey you, beers on Friday?")

    client = await written(desk, ADA)
    assert (client.part_id, desk.models.calls) == (clients, [])
    # The audiences are in the page's order, those as close
    desk.models.answers = [calls("final_result", part=2)]
    friend = await written(desk, BOB)

    assert friend.part_id == friends
    assert "Formal." in client.instructions
    assert "No sign-off." not in client.instructions
    assert "No sign-off." in friend.instructions
    assert "beers on Friday" in desk.models.calls[-1].content.decode()


async def test_a_draft_holds_no_email_to_anyone_but_its_reader(desk: SortingMail) -> None:
    await person(desk, "Ada", ADA, "ada@home.example", FAMILY)
    await person(desk, "Bob", FAMILY)
    async with desk.session() as session:
        claimed = await execute(session, AddPerson(name="Claimed"), actor=Actor.YOU)
        new = NewAddress(channel=Channel.EMAIL, address=BOB)
        claim = ClaimAddress(person_id=claimed.value.id, new=new, claimed_by="an email")
        await execute(session, claim, actor=Actor.JESS)
    quoted = "Fine by me.\n\nOn Monday, Bob <bob@example.com> wrote:\n> Bob's secret"
    # The fake mailbox gives two emails a search
    send(desk, f"Ada <{ADA}>", quoted, days_ago=2)
    send(desk, ADA, "For Ada and Bob.", days_ago=3, Cc=BOB)
    send(desk, "ada@home.example", "At your home address.", Cc=YOU)
    send(desk, f"ada@home.example, {BOB}", "For both.", days_ago=3)
    send(desk, BOB, "For Bob alone.")
    send(desk, FAMILY, "For Bob, at an address Ada has too.")
    desk.box.receive("Hello", "What Ada wrote.", sender=ADA)

    given = await written(desk, ADA)

    assert given.examples.index("At your home address.") < given.examples.index("Fine by me.")
    said = given.instructions + given.examples
    for other in ("Bob", "both", "What Ada wrote"):
        assert other not in said


async def test_without_a_page_the_style_is_plain_and_the_language_is_theirs(desk: SortingMail) -> None:
    given = await written(desk, ADA)
    assert (given.part_id, given.examples) == (EVERYWHERE, "")
    assert "Write plainly" in given.instructions
    assert "the last thing they wrote" in given.instructions
    assert desk.models.calls == []
