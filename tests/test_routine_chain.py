"""The parts of a routine that take a run (features §10): a script, a skill or your own words, each given what came before."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, says
from tests.library_desk import LibraryDesk, library_desk
from tests.outside_desk import read_by_models, unmarked_in
from tests.routine_desk import MAIL, RoutineDesk, built_in, own, routine_desk
from tests.script_desk import keep
from tests.script_desk import script as written
from tests.skill_desk import EXAMPLE, PASSES, SkillDesk, answers, skill
from tests.test_chat_steering import WHICH


@dataclass
class Desk:
    routines: RoutineDesk
    library: LibraryDesk
    skills: SkillDesk


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Desk]:
    work, root = Work(database, user_id), settings.data.root
    assert root is not None
    async with (
        routine_desk(settings, database, user_id, tmp_path, monkeypatch) as routines,
        code_desk(settings, work, routines.chats.models.secrets, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch) as library,
    ):
        monkeypatch.setattr("jess.commands.runs.questions.UNDO_FOR", timedelta(0))
        yield Desk(routines, library, SkillDesk(routines, root))


def script(name: str, **settings: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"part": {"type": "script", "script": name, "settings": settings}}


async def test_a_routine_of_one_script_makes_no_model_call(desk: Desk) -> None:
    await keep(desk.library, "adds", "said.append(given.text)")
    routine = await desk.routines.add(script("adds", text="All paid"))
    # What a part names is what it uses, before it ever ran
    uses = [each["uses"] for each in await desk.routines.chats.read("/automations") if each["uses"]]
    assert uses == [[{"kind": "script", "name": "adds"}]]
    before = len(desk.routines.chats.outside.calls)
    run = await desk.routines.run(routine)
    assert [(each["script"], each["state"], each["text"]) for each in run["parts"]] == [("adds", "shown", "All paid")]
    assert len(desk.routines.chats.outside.calls) == before
    (cost,) = await desk.routines.rows("SELECT sum(cost) AS dollars FROM runs")
    assert cost["dollars"] == 0


async def test_each_part_gets_what_those_before_it_found(desk: Desk) -> None:
    body = "raise ValueError('Broken')"
    await keep(desk.library, "breaks", body)
    await keep(desk.library, "adds", "said.extend(['four', given.text])")
    await desk.skills.write(skill(), EXAMPLE)
    follow = {"part": {"type": "skill", "skill": "minutes", "settings": {"language": "French"}}}
    routine = await desk.routines.add(script("breaks"), script("adds", text="five"), follow, own("Last", "Sum it up"))
    outside = desk.routines.chats.outside
    outside.answers = [
        answers(PASSES),
        calls("final_result", text="Decided: the blue one"),
        calls("final_result", text="Done"),
    ]
    run = await desk.routines.run(routine)
    assert [(each["name"], each["state"]) for each in run["parts"]] == [
        ("Breaks", "failed"),
        ("Adds", "shown"),
        ("Minutes", "shown"),
        ("Last", "shown"),
    ]
    followed, last = (json.loads(each.content)["messages"][-1]["content"] for each in outside.calls[-2:])
    for told in ('{"said": ["four", "five"]}', "Start with what was decided", '{"language": "French"}'):
        assert told in followed
    assert "Decided: the blue one" in last


async def test_what_someone_else_wrote_stays_theirs_from_part_to_part(desk: Desk) -> None:
    routine = await desk.routines.add(built_in(MAIL), own("Sum up", "What is there?"))
    await desk.routines.run(routine)
    tainted = await desk.routines.rows("SELECT tainted FROM runs WHERE trigger = 'routine_part'")
    assert tainted == [{"tainted": True}]


async def test_a_script_that_asks_goes_on_with_your_answer_and_so_do_the_parts_after_it(desk: Desk) -> None:
    await keep(desk.library, "asks", f"said.append(jess.ask_user(card={WHICH!r}).answer)", tools=["ask_user"])
    await keep(desk.library, "adds", "said.append(given.text)")
    routine = await desk.routines.add(script("asks"), script("adds", text="After"))
    run = await desk.routines.run(routine)
    assert [each["state"] for each in run["parts"]] == ["waiting", "working"]
    await desk.routines.answer({"template": "choose", "option": "fri"})
    await desk.routines.work()
    (run,) = await desk.routines.shown(routine)
    assert [(each["state"], each["text"]) for each in run["parts"]] == [("shown", "Friday"), ("shown", "After")]


async def test_a_script_gets_what_came_before_typed_when_it_takes_it(desk: Desk) -> None:
    files = written("counts", "said.append(str(given.found[0]['gave']['said']))")
    files[0]["text"] = files[0]["text"].replace('text: str = ""', "found: list[dict]")
    async with desk.library.code.run() as held:
        assert (await desk.library.write(held, files)).status == "done"
    await keep(desk.library, "adds", "said.extend(['four', given.text])")
    run = await desk.routines.run(await desk.routines.add(script("adds", text="five"), script("counts")))
    assert run["parts"][1]["text"] == "['four', 'five']"


async def test_the_chat_of_a_part_you_answer_gets_what_came_before_it(desk: Desk) -> None:
    routines, chats = desk.routines, desk.routines.chats
    routine = await routines.add(built_in(MAIL), own("Talk", "Ask me about it"), answered=True)
    chats.outside.answers = [says("Shall we?")]
    await routines.open(await routines.run(routine), 1)
    await chats.replied()
    assert "An email about the move" in read_by_models(chats.outside.calls)
    assert "An email about the move" not in unmarked_in(chats.outside.calls)
    assert "Two to answer" in unmarked_in(chats.outside.calls)
