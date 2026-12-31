"""What you ask for again (features §2, D170): one offer the second time, and none ever once you said no."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, says
from tests.model_run_rows import MODEL_RUNS
from tests.skill_desk import SkillDesk, noted, skill_desk

ASKS = ("Add up the hours of my invoices", "Add up the hours of these invoices of May", "Add up my invoices' hours")
JUDGED = {
    "same": True,
    "form": "script",
    "different": "Then I add them up the same way each time, and it costs nothing.",
    "before": "I read each invoice",
    "after": "12 hours at once",
}


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    root = data_folder(tmp_path / "dätä of")
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=root)})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SkillDesk]:
    async with skill_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def ask(desk: SkillDesk, said: str, *judged: Any) -> dict[str, Any]:  # noqa: ANN401
    """Done in two steps, in a new chat, which is read once all it led to is done."""
    chats = desk.routines.chats
    steps = [calls("items_search", text="invoice"), calls("spaces_list"), says("12 hours")]
    chats.outside.answers = [*steps, *judged]
    chat = await chats.talk(said)
    await desk.routines.work()
    assert chats.outside.answers == []
    return await chats.read(f"/chats/{chat['id']}")


async def answer(desk: SkillDesk, card: dict[str, Any], *, yes: bool) -> None:
    body = {"version": card["version"], "answer": {"template": "confirm", "confirmed": yes}}
    await desk.routines.chats.write("POST", f"/decisions/{card['id']}/answer", body)
    await desk.routines.chats.replied()


async def test_one_offer_the_second_time_and_none_after_a_no(desk: SkillDesk, monkeypatch: pytest.MonkeyPatch) -> None:
    first = await ask(desk, ASKS[0])
    assert first["question"] is None
    assert await desk.routines.rows("SELECT id FROM runs WHERE kind = 'model'") == []

    used = noted(monkeypatch)
    card = (await ask(desk, ASKS[1], calls("final_result", **JUDGED)))["question"]
    assert used[-1] == MODEL_RUNS["chats.same_task", "yours"].commands
    assert card["payload"]["title"] == "Make this a script?"
    assert "it costs nothing" in card["payload"]["line"]
    # It read your words, and nothing of what the work read
    told = str(desk.routines.chats.asked()["messages"])
    assert ASKS[0] in told
    assert "12 hours" not in told

    asked = len(desk.routines.chats.outside.calls)
    await answer(desk, card, yes=False)
    assert len(desk.routines.chats.outside.calls) == asked
    assert (await ask(desk, ASKS[2], calls("final_result", **JUDGED)))["question"] is None
    assert len(await desk.routines.rows("SELECT id FROM decisions")) == 1


async def test_yes_writes_it_in_the_chat_where_it_was_done(desk: SkillDesk) -> None:
    await ask(desk, ASKS[0])
    chat = await ask(desk, ASKS[1], calls("final_result", **{**JUDGED, "form": "skill"}))
    assert chat["question"]["payload"]["title"] == "Make this a skill?"
    desk.routines.chats.outside.answers = [says("Each time, I add up the hours.")]
    await answer(desk, chat["question"], yes=True)
    assert "make it a skill" in str(desk.routines.chats.asked()["messages"][-1])
    after = await desk.routines.chats.read(f"/chats/{chat['id']}")
    assert (after["question"], after["messages"][-1]["text"]) == (None, "Each time, I add up the hours.")


async def test_a_no_to_one_task_says_nothing_of_another_with_the_same_words(desk: SkillDesk) -> None:
    await ask(desk, ASKS[0])
    card = (await ask(desk, ASKS[1], calls("final_result", **JUDGED)))["question"]
    await answer(desk, card, yes=False)
    another = calls("final_result", **{**JUDGED, "same": False})
    assert (await ask(desk, "Add up the kilometres of my trips", another))["question"] is None
    # Closer in its words to the one refused, which is asked about first
    again = await ask(
        desk, "Add up the kilometres in the hours of my invoices", another, calls("final_result", **JUDGED)
    )
    assert again["question"]["payload"]["title"] == "Make this a script?"


async def test_another_task_or_one_with_nothing_to_keep_is_not_asked_about(desk: SkillDesk) -> None:
    await ask(desk, ASKS[0])
    # Nothing like it: no model is asked
    assert (await ask(desk, "Book the plumber for Tuesday morning"))["question"] is None
    nothing = {**JUDGED, "different": None, "before": None, "after": None}
    assert (await ask(desk, ASKS[1], calls("final_result", **{**nothing, "same": False})))["question"] is None
    assert (await ask(desk, ASKS[2], calls("final_result", **{**nothing, "form": "nothing"})))["question"] is None
    assert await desk.routines.rows("SELECT id FROM decisions") == []
