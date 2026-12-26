"""What Jess remembers from a chat and recalls in another (features §16, D136): the page, the prompt, the sources."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.layer import Actor, execute
from jess.commands.people.persons import AddPerson
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.agent_run import rows
from tests.brain_desk import CONTOSO, contoso_page, data_folder, edit, text_of
from tests.chat_desk import ChatDesk, chat_desk, words_of
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, calls_all, says
from tests.outside_desk import invite, read_by_models, read_week, tainted, unmarked_in

MARTA = {"kind": "person", "name": "Marta", "text": "Prefers email over calls"}


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


def run_of(chat: Any) -> UUID:  # noqa: ANN401
    return UUID(chat["messages"][-1]["work"]["run_id"])


async def page_sources(desk: ChatDesk, chat: Any) -> dict[str, tuple[list[str], list[str], bool]]:  # noqa: ANN401
    found = await rows(desk.work, "run_sources", run_of(chat))
    return {each["page"]: (each["projects"], each["people"], each["untrusted"]) for each in found if each["page"]}


async def test_what_you_say_in_a_chat_is_a_fact_that_another_recalls(desk: ChatDesk, data: Path) -> None:
    desk.outside.answers = [calls_all(("brain_remember", MARTA | {"said": "marta prefers email"})), says("Noted")]
    chat = await desk.talk("Marta prefers email, by the way.")

    page = data / "brain" / "people" / "Marta.md"
    assert "- Prefers email over calls (you said, " in text_of(page)
    async with desk.work.transaction() as session:
        (source,) = (await session.execute(text("SELECT run_id, message_id FROM fact_sources"))).all()
    assert tuple(source) == (run_of(chat), UUID(chat["messages"][0]["id"]))
    assert not await tainted(desk.work, chat["id"])

    edit(data / "brain" / "Core facts.md", "Lives in Lisbon\n")
    desk.outside.calls.clear()
    desk.outside.answers = [calls("brain_search", query="how to reach Marta"), says("By email")]
    other = await desk.talk("How do I reach Marta?")

    assert "Prefers email over calls" not in read_by_models(desk.outside.calls[:1])
    assert "Prefers email over calls" in unmarked_in(desk.outside.calls[1:])
    assert await page_sources(desk, other) == {
        "Core facts.md": ([], [], False),
        "people/Marta.md": ([], ["people/Marta.md"], False),
    }


async def test_a_page_that_holds_a_claim_is_marked_and_taints(desk: ChatDesk, data: Path) -> None:
    page = contoso_page(data)
    (data / "brain" / "projects").mkdir()
    edit(data / "brain" / "projects" / "Website.md", "Ends in May\n")
    edit(page, f"{text_of(page)}\n## Links\n- [[Website]]\n")
    desk.outside.answers = [calls("brain_read", page="contoso"), says("They move in March, says an email")]

    chat = await desk.talk("What about Contoso?")

    assert "Moves in March" in read_by_models(desk.outside.calls)
    assert "Moves in March" not in unmarked_in(desk.outside.calls)
    assert [each for texts in desk.outside.checks for each in texts if "Moves in March" in each]
    assert await tainted(desk.work, chat["id"])
    assert await page_sources(desk, chat) == {CONTOSO: (["projects/Website.md"], [CONTOSO], True)}


async def test_the_core_facts_stay_the_same_in_the_stable_part_and_an_edit_is_read_by_the_next_turn(
    desk: ChatDesk, data: Path
) -> None:
    core = data / "brain" / "Core facts.md"
    edit(core, "Lives in Lisbon\n")
    chat = await desk.talk("Hello")
    edit(core, "Lives in Porto\n")
    await desk.talk("Where do I live?", chat["id"])
    await desk.talk("Sure?", chat["id"])
    edit(core, "Lives in Lisbon\n")
    await desk.talk("And now?", chat["id"])

    asked = [desk.asked(number)["messages"] for number in range(4)]
    assert "Lives in Lisbon" in words_of(asked[0][0])
    assert all(each[0] == asked[0][0] for each in asked)
    # Each turn's own words: said once when they change, back to the first included
    last = [words_of(each[-1]) for each in asked]
    said = [[place for place in ("Lisbon", "Porto") if place in each] for each in last]
    assert said == [[], ["Porto"], [], ["Lisbon"]]


async def test_the_last_core_fact_forgotten_is_read_by_the_next_turn(desk: ChatDesk, data: Path) -> None:
    core = data / "brain" / "Core facts.md"
    edit(core, "Lives in Lisbon\nMarried to Paul\n")
    chat = await desk.talk("Hello")
    edit(core, "Lives in Lisbon\n")
    await desk.talk("Who am I?", chat["id"])

    said = words_of(desk.asked(1)["messages"][-1])
    assert "Lives in Lisbon" in said
    assert "Paul" not in said


async def test_a_chat_shortened_twice_leaves_each_fact_once(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, data: Path
) -> None:
    async with chat_desk(settings, database, user_id, tmp_path, context=4_000) as desk:
        long = "They fit the light well. " * 260
        desk.outside.answers = [says("Noted")]
        chat = await desk.talk(f"Marta prefers email over calls. {long}")
        said = "Marta prefers email over calls"
        for number, words in enumerate((MARTA["text"], "Marta prefers email over calls.")):
            facts = [MARTA | {"text": words, "said": said}]
            if number:
                facts.append({"kind": "person", "name": "Marta", "text": "Is busy", "source": "2 late replies"})
                # Which of two it is about can't be told: it is left out, and the rest goes on
                async with database.transaction(user_id=user_id) as session:
                    for _ in range(2):
                        await execute(session, AddPerson(name="Ana"), actor=Actor.YOU)
                facts.append({"kind": "person", "name": "Ana", "text": "Is away", "source": "a late reply"})
            distilled = calls("final_result", notes=[], tasks=[], facts=facts, summary="Tiles")
            desk.outside.answers = [distilled, says("Yes")]
            await desk.talk(f"More tiles. {long}", chat["id"])

        lines = [line for line in text_of(data / "brain" / "people" / "Marta.md").splitlines() if line[:2] == "- "]
        assert [line.partition(" (")[0] for line in lines] == ["- Prefers email over calls", "- Is busy"]
        assert ["you said" in line for line in lines] == [True, False]
        # The second time, the model was given what the page says already
        assert "Pages:\npeople/Marta.md" in words_of(desk.asked(-2)["messages"][-1])


async def test_when_the_brain_cant_be_searched_the_reply_says_so(desk: ChatDesk, data: Path) -> None:
    (data / "brain").rmdir()
    (data / "brain").write_text("not a folder")
    desk.outside.answers = [calls("brain_search", query="Marta"), says("I don't know.")]

    chat = await desk.talk("How do I reach Marta?")

    assert "brain_unavailable" in read_by_models(desk.outside.calls)
    assert "I couldn't search" in chat["messages"][-1]["text"]


async def test_your_words_stay_exact_after_reading_someone_elses(desk: ChatDesk, data: Path) -> None:
    await invite(desk.work, "Lunch")
    fact = MARTA | {"text": "Marta prefers email", "said": "Marta prefers email"}
    desk.outside.answers = [read_week(), calls_all(("brain_remember", fact)), says("Noted")]

    await desk.talk("Read my week. I don't think Marta prefers email. Thanks")

    assert "- I don't think Marta prefers email. (you said, " in text_of(data / "brain" / "people" / "Marta.md")
