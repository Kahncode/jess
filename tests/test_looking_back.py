"""Looking back on work (features §2, D164): only when there is something to learn, once, one change, a draft if tainted."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.layer import Actor, execute
from jess.commands.looking_back import quiet
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, says
from tests.items import space
from tests.model_run_rows import MODEL_RUNS
from tests.skill_desk import SkillDesk, noted, skill, skill_desk

LESSON: dict[str, Any] = {
    "change": "skill",
    "name": "minutes",
    "text": skill("Start with what was decided, in one line: they read it on a phone."),
    "why": "You read them on a phone",
    "different": "I'd write one line",
    "before": "Three paragraphs",
    "after": "Decided: the blue one",
}
SHORTER = "That is far too long"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    root = data_folder(tmp_path / "dätä of")
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=root)})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SkillDesk]:
    monkeypatch.setattr(quiet, "QUIET", timedelta(0))
    async with skill_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        await desk.write(skill())
        yield desk


async def corrected(desk: SkillDesk) -> None:
    """A chat that followed the skill, then you said what it gave is wrong."""
    chats = desk.routines.chats
    chats.outside.answers = [calls("skills_read", name="minutes"), says("A long page")]
    chat = await chats.talk("Write my minutes")
    chats.outside.answers = [calls("skills_corrected", name="minutes", said=SHORTER), says("One line")]
    await chats.talk(SHORTER, chat["id"])


async def looks(desk: SkillDesk) -> list[dict[str, Any]]:
    return await desk.routines.rows("SELECT result, tainted FROM runs WHERE kind = 'model' ORDER BY id")


async def test_a_correction_changes_the_skill_once_and_leads_to_nothing_more(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await corrected(desk)
    used = noted(monkeypatch)
    desk.outside.answers = [calls("final_result", **LESSON)]
    await desk.routines.work()
    assert frozenset().union(*used) == MODEL_RUNS["runs.look_back", "yours"].commands
    assert "on a phone" in str((await desk.settle())["minutes"].text)
    told = str(desk.routines.chats.asked()["messages"])
    assert SHORTER in told
    assert await looks(desk) == [{"result": "progress", "tainted": False}]
    assert await desk.routines.rows("SELECT id FROM decisions") == []
    due = "SELECT id FROM procrastinate_jobs WHERE status = 'todo' AND task_name = 'runs.once_quiet'"
    assert await desk.routines.rows(due) == []


async def test_a_lesson_from_someone_elses_words_is_a_draft_whatever_the_settings(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The commands that put it in use refuse the run too (`tests/test_skills_security.py`)."""
    await corrected(desk)
    await desk.routines.rows("UPDATE runs SET tainted = true WHERE chat_id IS NOT NULL RETURNING id")
    desk.outside.answers = [calls("final_result", **LESSON)]
    used = noted(monkeypatch)
    await desk.routines.work()
    assert frozenset().union(*used) == MODEL_RUNS["runs.look_back", "shared"].commands
    assert (await desk.settle())["minutes"].text == skill()
    (draft,) = await desk.drafts()
    assert draft["from_outside"]
    assert await looks(desk) == [{"result": "progress", "tainted": True}]


async def test_nothing_to_learn_or_turned_off_costs_nothing(desk: SkillDesk) -> None:
    chats = desk.routines.chats
    chats.outside.answers = [calls("spaces_list"), says("Two spaces")]
    await chats.talk("Which spaces do I have?")
    async with chats.work.transaction() as session:
        await execute(session, ChangeSettings(looks_back=False), actor=Actor.YOU)
    await corrected(desk)
    asked = len(chats.outside.calls)
    await desk.routines.work()
    assert (len(chats.outside.calls), await looks(desk)) == (asked, [])


async def test_it_changes_only_what_it_was_shown(desk: SkillDesk) -> None:
    await corrected(desk)
    other = {**LESSON, "name": "theme", "text": skill("Always red.", "theme")}
    desk.outside.answers = [calls("final_result", **other), calls("final_result", change="nothing")]
    await desk.routines.work()
    assert desk.outside.answers == []
    assert "Always red" not in str((await desk.settle())["theme"].text)
    assert await looks(desk) == [{"result": "silent", "tainted": False}]


async def test_what_you_undo_once_it_ended_is_looked_back_on(desk: SkillDesk) -> None:
    chats = desk.routines.chats
    async with chats.work.transaction() as session:
        home = str(await space(session, "Home"))
    chats.outside.answers = [calls("items_create", title="Paint", space_id=home), says("Added")]
    await chats.talk("Remind me to paint")
    await desk.routines.work()
    assert await looks(desk) == []
    (turn,) = await desk.routines.rows("SELECT change_set_id FROM runs WHERE chat_id IS NOT NULL")
    await desk.routines.undo(turn)
    chats.outside.answers = [calls("final_result", change="nothing")]
    await desk.routines.work()
    assert await looks(desk) == [{"result": "silent", "tainted": False}]
