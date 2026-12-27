"""An answer read from the brain, and a chat about one of its pages: what the models read, and what code checks."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import CONTOSO, contoso_page, data_folder, edit
from tests.chat_desk import ChatDesk, chat_desk
from tests.fake_openrouter import calls, says
from tests.outside_desk import read_by_models, tainted, unmarked_in

CLAIM = "Moves in March"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    data = data_folder(tmp_path)
    contoso_page(data)
    return data


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, data: Path, tmp_path: Path
) -> AsyncIterator[ChatDesk]:
    settings = settings.model_copy(update={"data": DataSettings(root=data)})
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


def found(answer: str | None, files: list[int], facts: list[int], known: str = "stated") -> Any:  # noqa: ANN401
    return calls("final_result", answer=answer, files=files, facts=facts, known=known)


async def ask(desk: ChatDesk, question: str = "When does Contoso move?") -> Any:  # noqa: ANN401
    answer = await desk.api.get("/api/brain/answer", params={"q": question})
    assert answer.status_code == 200, answer.text
    return answer.json()


async def test_an_answer_names_only_files_it_was_given_and_is_as_sure_as_its_weakest_fact(desk: ChatDesk) -> None:
    # The first names a file that isn't there: it is asked again
    desk.outside.answers = [found("In March.", [2], []), found("In March, they say.", [1], [1, 2])]
    answer = await ask(desk)
    assert answer == {
        "answer": "In March, they say.",
        "files": [{"path": CONTOSO, "name": "Contoso", "kind": "company"}],
        "confidence": "claimed",
        "source": "an email",
        "left_out": False,
    }
    assert CLAIM in read_by_models(desk.outside.calls)
    assert CLAIM not in unmarked_in(desk.outside.calls)


@pytest.mark.parametrize(
    ("facts", "known", "confidence"),
    [
        # No fact shows that you said it
        ([], "stated", None),
        ([], "inferred", "inferred"),
        ([], "claimed", "claimed"),
        ([1], "stated", "stated"),
        ([1], "inferred", "inferred"),
    ],
)
async def test_you_said_so_only_when_a_fact_named_shows_it(
    desk: ChatDesk, data: Path, facts: list[int], known: str, confidence: str | None
) -> None:
    edit(data / "brain" / CONTOSO, "A client.\n\n## Facts\n- Sells boilers (you said, 2026-12-01)\n")
    desk.outside.answers = [found("Boilers.", [1], facts, known)]
    answer = await ask(desk, "Contoso")
    assert (answer["answer"], [file["path"] for file in answer["files"]]) == ("Boilers.", [CONTOSO])
    assert (answer["confidence"], answer["source"]) == (confidence, None)


async def test_the_pages_are_sources_of_the_run_and_a_claim_outside_the_facts_marks_a_page_whole(
    desk: ChatDesk, data: Path
) -> None:
    edit(data / "brain" / CONTOSO, "Contoso, a client\n\n## Notes\n- Owes nothing (claimed by an email, 2026-12-10)\n")
    desk.outside.answers = [found("A client.", [1], [])]
    await ask(desk, "Contoso")
    assert "Contoso, a client" in read_by_models(desk.outside.calls)
    assert "Contoso, a client" not in unmarked_in(desk.outside.calls)
    async with desk.work.transaction() as session:
        query = "SELECT s.page, s.untrusted, r.tainted FROM run_sources s JOIN runs r ON r.id = s.run_id"
        assert [tuple(row) for row in await session.execute(text(query))] == [(CONTOSO, True, True)]


async def test_none_has_it_and_typing_calls_no_model(desk: ChatDesk) -> None:
    found_pages = (await desk.read("/brain/search?q=contoso"))["results"]
    assert [page["path"] for page in found_pages] == [CONTOSO]
    assert (await ask(desk, "tomatoes"))["answer"] is None
    assert desk.outside.calls == []

    desk.outside.answers = [found(None, [1], [1])]
    answer = await ask(desk, "Contoso's phone number")
    assert (answer["answer"], answer["files"], answer["confidence"]) == (None, [], None)


async def test_a_claim_that_gives_orders_is_left_out_of_the_answer(desk: ChatDesk) -> None:
    desk.outside.orders = [CLAIM]
    desk.outside.answers = [found("They pay late.", [1], [1])]
    answer = await ask(desk)
    assert (answer["confidence"], answer["source"], answer["left_out"]) == ("inferred", "4 invoices", True)
    assert CLAIM not in read_by_models(desk.outside.calls)


async def test_at_the_spending_limit_nothing_is_asked(desk: ChatDesk) -> None:
    await desk.models.limit("0.01")
    refused = await desk.api.get("/api/brain/answer", params={"q": "Contoso"})
    assert (refused.status_code, refused.json()["error"]) == (409, "over_limit")
    assert desk.outside.calls == []


async def test_a_chat_opened_on_a_page_knows_it_and_what_others_claim_there_taints_it(desk: ChatDesk) -> None:
    desk.outside.answers = [says("Noted.")]
    chat = await desk.talk("This is wrong", page=CONTOSO)
    assert chat["page"]["name"] == "Contoso"
    assert "Pays late (worked out, 4 invoices, 2026-12-01)" in read_by_models(desk.outside.calls)
    assert CLAIM not in unmarked_in(desk.outside.calls)
    assert await tainted(desk.work, chat["id"])
    refused = await desk.write("POST", "/chats", {"text": "Hi", "page": "people/Nobody.md"}, status=404)
    assert refused["error"] == "page_not_found"
