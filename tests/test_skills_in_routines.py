"""A routine relies on a skill only once its example passed, and asks you before it runs with one that keeps failing."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.runs.leases import HeldRun
from jess.commands.skills.listing import skill_index
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, says
from tests.model_run_rows import MODEL_RUNS
from tests.routine_desk import own
from tests.skill_desk import EXAMPLE, FAILS, PASSES, SkillDesk, answers, skill, skill_desk

FIXED = {
    "text": skill("Start with what was decided, in one line."),
    "why": "You want them short",
    "different": "I'd write one line",
    "before": "Three paragraphs",
    "after": "Decided: the blue one",
}


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SkillDesk]:
    async with skill_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        await desk.write(skill())
        yield desk


def follow() -> Any:  # noqa: ANN401
    return calls("skills_read", name="minutes")


async def run(desk: SkillDesk, routine: dict[str, Any], *replies: Any) -> str:  # noqa: ANN401
    """What the part's run was told of the skill it read. `replies`: the example's answers."""
    chats = desk.routines.chats
    before = len(chats.outside.calls)
    chats.outside.answers = [follow(), *replies, calls("final_result", text="Here")]
    await desk.routines.run(routine)
    return str(chats.asked()["messages"][-1]) if len(chats.outside.calls) > before else ""


async def test_a_routine_uses_a_changed_skill_only_once_its_example_passes(desk: SkillDesk) -> None:
    routine = await desk.routines.add(own("Minutes", "Write my minutes"))
    assert "Start with what was decided" in await run(desk, routine, answers(PASSES))
    # Checked once for each version
    assert "Start with what was decided" in await run(desk, routine)

    await desk.write(skill("Start with who was there."))
    told = await run(desk, routine, answers(FAILS))
    assert "skill_not_ready" in told
    assert "who was there" not in told
    assert "skill_not_ready" in await run(desk, routine)

    await desk.write(skill("Start with the date."), None)
    assert "no recorded example" in await run(desk, routine)
    await desk.write(skill("Start with the date."), EXAMPLE)
    assert "Start with the date" in await run(desk, routine, answers(PASSES))
    listed = await desk.listed()
    assert listed is not None
    assert listed["routines"] == [routine["runs_as"]]


async def test_one_a_routine_uses_is_never_parked(desk: SkillDesk, database: Database, user_id: UUID) -> None:
    routine = await desk.routines.add(own("Minutes", "Write my minutes"))
    await run(desk, routine, answers(PASSES))

    async def indexed() -> bool:
        async with database.transaction(user_id=user_id) as session:
            return "minutes" in (await skill_index(session, [], datetime.now(UTC) + timedelta(days=2000)) or "")

    assert await indexed()
    await desk.routines.chats.write("DELETE", f"/routines/{routine['id']}")
    assert not await indexed()


async def corrected_twice(desk: SkillDesk) -> dict[str, Any]:
    chats = desk.routines.chats
    chats.outside.answers = [follow(), says("A long page")]
    chat = await chats.talk("Write my minutes")
    for said in ("That is far too long", "Still too long"):
        chats.outside.answers = [calls("skills_corrected", name="minutes", said=said), says("Another page")]
        chat = await chats.talk(said, chat["id"])
    return chat


async def test_corrected_twice_in_a_row_a_fix_waits_and_its_routine_asks_first(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    routines = desk.routines
    routine = await routines.add(own("Minutes", "Write my minutes"))
    await run(desk, routine, answers(PASSES))
    asked: list[frozenset[str]] = []
    work = HeldRun.work

    def noted(held: HeldRun, commands: frozenset[str] = frozenset()) -> Work:
        asked.append(commands)
        return work(held, commands)

    monkeypatch.setattr(HeldRun, "work", noted)
    await corrected_twice(desk)
    asked.clear()
    routines.chats.outside.answers = [answers(FIXED)]
    await routines.work()

    # From a model with no tool, told what you said: only a draft
    request = routines.chats.asked()
    assert [each["function"]["name"] for each in request["tools"]] == ["final_result"]
    assert "Still too long" in str(request["messages"])
    assert set(asked) == {MODEL_RUNS["skills.fix_run", "yours"].commands}
    (draft,) = await desk.drafts()
    assert (await desk.settle())["minutes"].text == skill()

    calls_before = len(routines.chats.outside.calls)
    assert await run(desk, routine) == ""
    (card,) = await routines.rows("SELECT payload FROM decisions WHERE state = 'open'")
    assert "went wrong twice" in card["payload"]["title"]
    assert len(routines.chats.outside.calls) == calls_before

    # Your yes is for one run
    routines.chats.outside.answers = [follow(), calls("final_result", text="Here")]
    await routines.answer({"template": "choose", "option": "try_now"})
    await routines.claim(routine)
    await routines.work()
    assert len(routines.chats.outside.calls) == calls_before + 2

    await desk.use(draft)
    assert "in one line" in await run(desk, routine, answers(PASSES))
    assert await routines.rows("SELECT id FROM decisions WHERE state = 'open'") == []


async def test_a_fix_never_takes_what_you_wrote_while_it_was_drafted(desk: SkillDesk) -> None:
    await corrected_twice(desk)
    gate = asyncio.Event()
    reply = calls("final_result", gate=gate, **FIXED)
    desk.routines.chats.outside.answers = [reply]
    async with asyncio.timeout(30), asyncio.TaskGroup() as group:
        group.create_task(desk.routines.work())
        await reply.asked.wait()
        desk.path().write_text(skill("Start with what was decided.\n\nAnd mine."), encoding="utf-8")
        gate.set()
    assert await desk.drafts() == []
    assert (await desk.settle())["minutes"].text == skill("Start with what was decided.\n\nAnd mine.")


async def test_only_your_own_words_correct_a_skill(desk: SkillDesk) -> None:
    chats = desk.routines.chats
    chats.outside.answers = [follow(), says("A long page")]
    chat = await chats.talk("Write my minutes")
    chats.outside.answers = [calls("skills_corrected", name="minutes", said="It was wrong"), says("OK")]
    await chats.talk("Thanks, just right", chat["id"])
    assert "not_said" in str(chats.asked()["messages"][-1])
    assert await desk.routines.rows("SELECT 1 FROM skill_uses WHERE corrected IS NOT NULL") == []


async def test_one_a_part_names_is_never_parked_though_it_never_ran(
    desk: SkillDesk, database: Database, user_id: UUID
) -> None:
    follow = {"part": {"type": "skill", "skill": "minutes", "settings": {}}}
    routine = await desk.routines.add(follow)
    async with database.transaction(user_id=user_id) as session:
        assert "minutes" in (await skill_index(session, [], datetime.now(UTC) + timedelta(days=2000)) or "")
    listed = await desk.listed()
    assert listed is not None
    assert listed["routines"] == [routine["runs_as"]]
