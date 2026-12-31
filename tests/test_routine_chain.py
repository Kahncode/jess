"""The parts of a routine that take a run (features §10): a script, a skill or your own words, each given what came before."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.library.decided import LockScript
from jess.commands.repairs import mending
from jess.commands.repairs.mending import Fix
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, says
from tests.items import space
from tests.library_desk import LibraryDesk, library_desk
from tests.outside_desk import read_by_models, unmarked_in
from tests.routine_desk import MAIL, RoutineDesk, built_in, own, routine_desk
from tests.script_desk import keep, you
from tests.script_desk import script as written
from tests.skill_desk import EXAMPLE, PASSES, SkillDesk, answers, skill
from tests.test_chat_steering import WHICH

CREATED = "SELECT id FROM tool_calls WHERE tool = 'items_create' AND status = 'done'"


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
    # Locked, nothing mends it
    await you(desk.library, LockScript(name="breaks", locked=True))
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


@pytest.mark.parametrize(
    ("becomes", "shown", "cards", "state"),
    [
        ("said.append(given.text[:2])", ("shown", "12"), [], ("mended", 1)),
        (
            "said.append(str(int(given.text)))  # Again",
            ("failed", "It broke, and I couldn't mend it. A card asks you what to do"),
            [{"kind": "scripts.stuck"}],
            ("stuck", 3),
        ),
    ],
)
async def test_a_script_that_breaks_is_mended_there_or_asked_about_and_the_next_part_goes_on(  # noqa: PLR0913, PLR0917 - a row
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    becomes: str,
    shown: tuple[str, str],
    cards: list[dict[str, str]],
    state: tuple[str, int],
) -> None:
    _fixing(monkeypatch, becomes)
    await keep(desk.library, "reads", "said.append(str(int(given.text)))")
    await keep(desk.library, "adds", "said.append(given.text)")
    routine = await desk.routines.add(script("reads", text="12 eggs"), script("adds", text="After"))
    run = await desk.routines.run(routine)
    said = [(each["state"], each["text"] or each["problem"]) for each in run["parts"]]
    assert said == [shown, ("shown", "After")]
    assert await desk.routines.rows("SELECT kind FROM decisions") == cards
    failures = "SELECT 1 FROM notifications WHERE kind = 'failure'"
    assert len(await desk.routines.rows(failures)) == len(cards)
    # What its page in Automations shows, which the open apps are told to read again at each step
    (repair,) = next(each["repairs"] for each in await desk.routines.chats.read("/automations") if each["repairs"])
    assert (repair["state"], repair["tries"], bool(repair["decision_id"])) == (*state, bool(cards))
    told = "SELECT 1 FROM events WHERE 'script_repairs' = ANY(tables)"
    assert len(await desk.routines.rows(told)) == 2 + state[1]


def _fixing(monkeypatch: pytest.MonkeyPatch, body: str) -> None:
    """Each try gives this. `reads` has no tool, whatever it does."""

    async def fixes(*_: object) -> Fix:
        return Fix.model_validate({"files": written("reads", body)})

    async def nothing(*_: object) -> None:
        return None

    monkeypatch.setattr(mending, "_answer", fixes)
    monkeypatch.setattr(mending, "_shows_nothing", nothing)
    monkeypatch.setattr(mending, "_look", nothing)


async def test_tried_again_only_the_part_that_broke_runs(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    _fixing(monkeypatch, "said.append(str(int(given.text)))  # Again")
    makes = 'jess.items_create(title="Paint", space_id=given.text)\nsaid.append("Made")'
    await keep(desk.library, "makes", makes, tools=["items_create"])
    await keep(desk.library, "reads", "said.append(str(int(given.text)))")
    async with desk.library.code.work.transaction() as session:
        home = await space(session, "Home")
    parts = script("makes", text=str(home)), script("reads", text="12 eggs"), script("makes", text=str(home))
    routine = await desk.routines.add(*parts)
    run = await desk.routines.run(routine)
    assert [each["state"] for each in run["parts"]] == ["shown", "failed", "shown"]
    runs = "SELECT count(*) AS n FROM runs WHERE trigger IN ('wake', 'test_fire')"
    before = [await desk.routines.rows(each) for each in (CREATED, runs)]
    assert len(before[0]) == 2

    _fixing(monkeypatch, "said.append(given.text[:2])")
    await desk.routines.answer({"template": "choose", "option": "try_again"})
    await desk.routines.work()
    (run,) = await desk.routines.shown(routine)
    assert [(each["state"], each["text"]) for each in run["parts"]] == [
        ("shown", "Made"),
        ("shown", "12"),
        ("shown", "Made"),
    ]
    assert [await desk.routines.rows(each) for each in (CREATED, runs)] == before


async def test_a_part_in_your_words_tried_again_is_told_what_it_did(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixing(monkeypatch, "said.append(str(int(given.text)))  # Again")
    await keep(desk.library, "reads", "said.append(str(int(given.text)))")
    outside = desk.routines.chats.outside
    reads = calls("scripts_run", name="reads", given={"text": "12 eggs"})
    outside.answers = [reads, calls("final_result", text="All but the eggs")]
    routine = await desk.routines.add(own("Count", "Count the eggs"))
    await desk.routines.run(routine)

    _fixing(monkeypatch, "said.append(given.text[:2])")
    outside.answers = [reads, calls("final_result", text="12 eggs in all")]
    before = len(outside.calls)
    await desk.routines.answer({"template": "choose", "option": "try_again"})
    await desk.routines.work()
    told = json.loads(outside.calls[before].content)["messages"][-1]["content"]
    assert "All but the eggs" in told
    assert "'text': '12 eggs'" in told
    (run,) = await desk.routines.shown(routine)
    assert [(each["state"], each["text"]) for each in run["parts"]] == [("shown", "12 eggs in all")]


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
