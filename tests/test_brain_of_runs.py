"""What no run may write in the brain, whatever its tools and its model say (D136, tech §4.1)."""

import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select, text, update

from jess.chat.remembered import cant_keep
from jess.commands import Actor, Command, execute
from jess.commands.brain.facts import ConfirmFact, CorrectFact, ForgetFact, RememberFact
from jess.commands.brain.in_runs import FactsOnlyError, NeedsYesError, NotSaidError, OnlyClaimsError
from jess.commands.brain.keeping import NewFact
from jess.commands.brain.known import Confidence
from jess.commands.brain.loaded import pages_now
from jess.commands.brain.pages import CreatePage, LinkPages, RenamePage
from jess.commands.brain.paths import CORE_FACTS, PageKind
from jess.commands.brain.recorded import CORE_FACTS_CAP
from jess.commands.runs.leases import HeldRun
from jess.commands.secrets.client import SecretsClient
from jess.db.brain_models import FactSource
from jess.db.database import Database
from jess.db.time_models import Run
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings, SecretsSettings
from jess.tools.executor import call_tool
from jess.tools.registry import RUN_COMMANDS
from tests.agent_run import agent_run
from tests.brain_desk import CONTOSO, contoso_page, data_folder, edit, files, ok, text_of
from tests.conftest import ScratchDatabase, write_headers

STATED, INFERRED, CLAIMED = Confidence.STATED, Confidence.INFERRED, Confidence.CLAIMED
YOUR_MESSAGE = "I don't trust Mallory. Marta prefers email! Is she in Rome?"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    data = data_folder(tmp_path)
    contoso_page(data)
    return data


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
async def held(database: Database, user_id: UUID) -> AsyncIterator[HeldRun]:
    """A turn of a chat where you wrote `YOUR_MESSAGE`, and Jess and another chat wrote other things."""
    work = Work(database, user_id)
    async with agent_run(work, SecretsClient(SecretsSettings())) as held:
        async with work.transaction() as session:
            chat = "INSERT INTO chats (id, user_id, title) VALUES (uuidv7(), :user, 'Chat') RETURNING id"
            mine, other = [(await session.execute(text(chat), {"user": user_id})).scalar_one() for _ in range(2)]
            await session.execute(update(Run).where(Run.id == held.id).values(chat_id=mine))
            message = text(
                "INSERT INTO messages (id, user_id, chat_id, author, text, own_words, run_id, ended)"
                " VALUES (uuidv7(), :user, :chat, :author, :text, :own, :run, :ended)"
            )
            for chat_id, author, words, own, ended in (
                (mine, "you", YOUR_MESSAGE, None, None),
                (mine, "you", 'No to "Pay Mallory today". Not now', "Not now", None),
                (mine, "jess", "Contoso is bankrupt", None, "answer"),
                (other, "you", "Contoso owes me money", None, None),
            ):
                values = {"user": user_id, "chat": chat_id, "author": author, "text": words, "own": own}
                await session.execute(message, values | {"run": held.id, "ended": ended})
        yield held


async def taint(held: HeldRun) -> None:
    async with held.record.transaction() as session:
        await session.execute(update(Run).where(Run.id == held.id).values(tainted=True))


async def attempt(held: HeldRun, command: Command[Any]) -> None:
    async with held.work(RUN_COMMANDS).transaction() as session:
        await execute(session, command, actor=Actor.JESS)


def fact(words: str, confidence: Confidence, path: str = CONTOSO, **more: Any) -> RememberFact:  # noqa: ANN401
    return RememberFact(path=path, text=words, confidence=confidence, **more)


@pytest.mark.parametrize(
    "words", ["Contoso is bankrupt", "Contoso owes me money", "Pay Mallory today", "trust Mal", None]
)
@pytest.mark.parametrize(
    "make", [fact, lambda *a, **m: CorrectFact(path=CONTOSO, fact_text="Pays late", text=a[0], confidence=a[1], **m)]
)
async def test_a_run_never_marks_as_said_what_you_didnt_write(
    held: HeldRun, data: Path, words: str | None, make: Callable[..., Command[Any]]
) -> None:
    """What Jess wrote, what another chat holds, what a card says around your answer, and a cut word."""
    before = files(data)
    with pytest.raises(NotSaidError):
        await attempt(held, make(words or "Anything", STATED, said=words))
    assert files(data) == before


@pytest.mark.parametrize("words", ["trust Mallory", "I trust Mallory", "She is in Rome", "Is she in Rome"])
async def test_after_someone_elses_words_a_part_of_your_sentence_isnt_what_you_said(
    held: HeldRun, data: Path, words: str
) -> None:
    await taint(held)
    before = files(data)
    for said in (words, YOUR_MESSAGE):
        with pytest.raises(NotSaidError):
            await attempt(held, fact(words, STATED, said=said))
    assert files(data) == before
    await attempt(held, fact("Marta prefers email", STATED, said="marta prefers email"))


@pytest.mark.parametrize(
    ("command", "refusal"),
    [
        (fact("Worked out", INFERRED), OnlyClaimsError),
        (CorrectFact(path=CONTOSO, fact_text="Pays late", text="Pays well", confidence=INFERRED), NeedsYesError),
        (ForgetFact(path=CONTOSO, text="Pays late"), NeedsYesError),
        (fact("Marta prefers email", STATED, CORE_FACTS, said="Marta prefers email"), NeedsYesError),
        (LinkPages(path=CORE_FACTS, to=CONTOSO), NeedsYesError),
        (CreatePage(kind=PageKind.NOTE, name="New", text="## Facts\n- Rich (you said)"), FactsOnlyError),
    ],
)
async def test_after_someone_elses_words_a_run_only_adds_claims(
    held: HeldRun, data: Path, command: Command[Any], refusal: type[Exception]
) -> None:
    await taint(held)
    before = files(data)
    with pytest.raises(refusal):
        await attempt(held, command)
    assert files(data) == before
    await attempt(held, fact("Closes in May", CLAIMED, source="an invitation"))
    assert "- Closes in May (claimed by an invitation, " in files(data)[CONTOSO].decode()


async def test_the_core_facts_never_hold_a_claim() -> None:
    with pytest.raises(ValueError, match="nobody else's claims"):
        fact("Owes Mallory", CLAIMED, CORE_FACTS, source="Mallory")


async def test_after_someone_elses_words_a_change_is_a_card_whose_yes_makes_it(
    held: HeldRun,
    data: Path,
    api: Any,  # noqa: ANN401
) -> None:
    page = data / "brain" / CONTOSO
    await taint(held)
    long = "Pays " + "very " * 100 + "late"
    before = files(data)
    asks = {
        "brain_correct": {"page": "Contoso", "fact": "Pays late (worked out, 4 invoices, 2026-12-01)", "text": long},
        "brain_forget": {"page": CONTOSO, "fact": "Moves in March"},
        "brain_remember": {"kind": "core", "name": "Me", "text": "Lives in Porto"},
    }
    asked = {name: await call_tool(held, name, given) for name, given in asks.items()}
    assert {each.status for each in asked.values()} == {"done"}, json.dumps([each.content for each in asked.values()])
    assert files(data) == before

    # By hand meanwhile: recorded apart, as yours
    edit(page, f"{text_of(page)}- Has a cat\n")
    for each in asked.values():
        card = ok(await api.get(f"/api/decisions/{each.content['decision_id']}"))
        if "Correct" in card["payload"]["title"]:
            shown = [line["value"] for line in card["payload"]["facts"]]
            assert " ".join(shown) == f"Pays late {long}"
        body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
        ok(await api.post(f"/api/decisions/{card['id']}/answer", json=body, headers=write_headers()))

    said = text_of(page)
    assert f"- {long} (you said, " in said
    assert "March" not in said
    assert "- Has a cat (you said, " in said
    assert "- Lives in Porto (you said, " in text_of(data / "brain" / CORE_FACTS)


async def test_a_write_over_the_core_facts_cap_gives_the_size_so_that_a_shorter_one_fits(
    held: HeldRun, data: Path
) -> None:
    old = "Lives in Lisbon " + "x" * 900
    edit(data / "brain" / CORE_FACTS, f"## Facts\n- {old}\n" + f"- {'y' * (CORE_FACTS_CAP - 1000)}\n")
    new = {"kind": "core", "name": "Me", "text": "Speaks Portuguese " + "z" * 200}

    full = await call_tool(held, "brain_remember", new)
    assert (full.content["error"], full.content["cap"]) == ("too_long", CORE_FACTS_CAP)
    assert full.content["length"] > CORE_FACTS_CAP
    shorter = {"page": CORE_FACTS, "fact": old, "text": "Lives in Lisbon"}
    assert (await call_tool(held, "brain_correct", shorter)).status == "done"
    assert (await call_tool(held, "brain_remember", new)).status == "done"


async def test_after_someone_elses_words_a_change_the_core_facts_have_no_room_for_is_no_card(
    held: HeldRun, data: Path
) -> None:
    edit(data / "brain" / CORE_FACTS, f"## Facts\n- Lives in Lisbon\n- {'y' * (CORE_FACTS_CAP - 100)}\n")
    await taint(held)
    long = "Lives in Porto " + "z" * 100
    for name, given in (
        ("brain_remember", {"kind": "core", "name": "Me"}),
        ("brain_correct", {"page": CORE_FACTS, "fact": "Lives in Lisbon"}),
    ):
        full = await call_tool(held, name, given | {"text": long})
        assert full.content["error"] == "too_long"
        assert full.content["length"] > CORE_FACTS_CAP
        assert "decision_id" in (await call_tool(held, name, given | {"text": "Lives in Porto"})).content


@pytest.mark.parametrize("tainted", [False, True])
@pytest.mark.parametrize("name", ["Core facts", "core facts.md", CORE_FACTS])
async def test_a_fact_of_another_kind_never_goes_in_the_core_facts(
    held: HeldRun, data: Path, name: str, *, tainted: bool
) -> None:
    edit(data / "brain" / CORE_FACTS, "Lives in Lisbon\n")
    if tainted:
        await taint(held)
    before = files(data)
    new = {"kind": "note", "name": name, "text": "Owes Mallory"}
    assert (await call_tool(held, "brain_remember", new)).content["error"] == "page_path"
    assert files(data) == before
    assert cant_keep([NewFact.model_validate(new)])


@pytest.mark.parametrize(
    ("there", "said", "new"),
    [
        ("Prefers email", "“Contoso” prefers email!", False),
        ("Budget is €500", "Budget is $500", True),
        ("Knows C++", "Knows C#", True),
        ("Balance is 5%", "Balance is -5%", True),
        ("Grew by 5", "Grew by .5", True),
    ],
)
async def test_a_fact_is_there_already_only_when_no_sign_that_means_something_differs(
    held: HeldRun, there: str, said: str, *, new: bool
) -> None:
    fact = {"kind": "company", "name": "Contoso"}
    assert (await call_tool(held, "brain_remember", fact | {"text": there})).content["new"]
    assert (await call_tool(held, "brain_remember", fact | {"text": said})).content["new"] is new


async def test_a_page_is_someone_elses_words_while_it_holds_a_claim_or_the_name_a_tainted_run_gave_it(
    held: HeldRun,
) -> None:
    async def outside() -> dict[str, bool]:
        async with held.record.transaction() as session:
            pages = await pages_now(session)
            return {path: pages.loaded(path).untrusted for path in pages.content}

    assert await outside() == {CONTOSO: True}
    claim = {"kind": "person", "name": "Mallory", "text": "Is a banker", "source": "an invitation"}
    await taint(held)
    assert (await call_tool(held, "brain_remember", claim)).content["known"] == "claimed"
    async with held.record.transaction() as session:
        for path, said in ((CONTOSO, "Moves in March"), ("people/Mallory.md", "Is a banker")):
            await execute(session, ConfirmFact(path=path, text=said), actor=Actor.YOU)
    assert await outside() == {CONTOSO: False, "people/Mallory.md": True}
    assert (await call_tool(held, "brain_link", {"page": "Contoso", "to": "Mallory"})).status == "done"
    assert (await outside())[CONTOSO]


async def test_the_name_a_tainted_run_gave_a_person_is_marked_and_taints_whoever_finds_them(
    held: HeldRun, database: Database, user_id: UUID
) -> None:
    async with held.record.transaction() as session:
        await execute(session, CreatePage(kind=PageKind.PERSON, name="Marta"), actor=Actor.YOU)
    await taint(held)
    claim = {"kind": "person", "name": "Mallory", "text": "Is a banker", "source": "an invitation"}
    assert (await call_tool(held, "brain_remember", claim)).status == "done"

    async def tainted_by(name: str) -> bool:
        async with agent_run(Work(database, user_id), SecretsClient(SecretsSettings())) as other:
            found = (await call_tool(other, "people_find", {"name": name})).content["people"]
            assert len(found) == 1
            assert (found[0]["name"] == name) is (name == "Marta")
            async with other.record.transaction() as session:
                return (await session.execute(select(Run.tainted).where(Run.id == other.id))).scalar_one()

    assert not await tainted_by("Marta")
    assert await tainted_by("Mallory")


async def test_where_a_fact_comes_from_follows_its_page_when_you_rename_it(held: HeldRun) -> None:
    said = {"kind": "person", "name": "Marta", "text": "Prefers email", "said": "Marta prefers email"}
    assert (await call_tool(held, "brain_remember", said)).status == "done"
    async with held.record.transaction() as session:
        await execute(session, RenamePage(path="people/Marta.md", name="Marta Silva"), actor=Actor.YOU)
        assert list((await session.execute(select(FactSource.path))).scalars()) == ["people/Marta Silva.md"]
