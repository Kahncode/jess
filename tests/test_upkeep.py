"""Scripts and skills kept in order each week (tech §4.6): what it changes, says and leaves."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from jess.commands.settings import Upkeep as Often
from jess.commands.upkeep import asking, mending, scripts
from jess.commands.upkeep.asking import NAME
from jess.commands.upkeep.routine import next_upkeep, turn_on
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from tests import library_desk as checks
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls
from tests.library_desk import FILES, SCRIPT, TOTAL
from tests.model_run_rows import MODEL_RUNS, OF_UPKEEP
from tests.routine_desk import own
from tests.skill_desk import EXAMPLE, FAILS, PASSES, answers, noted, skill
from tests.upkeep_desk import SAID, SHARED, Upkeep, adding, all_passed, mended, sharing, tidied, upkeep_desk

LETTER, NOTE = "library/scripts/letter.py", "library/scripts/note.py"
RECAP = skill(name="recap", description="Turning notes into short minutes")
OTHER_EXAMPLE = EXAMPLE.replace("the blue one", "the red one")


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(  # noqa: PLR0913, PLR0917 - what stands around it
    request: pytest.FixtureRequest,
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Upkeep]:
    """With the real checks for the test marked so, and a stand-in for the others."""
    real = getattr(request, "param", None) == "real"
    async with upkeep_desk(settings, database, user_id, tmp_path, monkeypatch, real_checks=real) as desk:
        yield desk


async def count(desk: Upkeep, name: str) -> Any:  # noqa: ANN401
    async with desk.library.code.run() as held:
        ran = await desk.library.run(held, name, text="the blue-green one")
        return ran.content["answer"]["words"]


@pytest.mark.parametrize("desk", ["real"], indirect=True)
async def test_two_helpers_that_are_the_same_become_one_and_one_undo_brings_them_back(
    desk: Upkeep, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The real checks take seconds each time: they are for the merge, with the tests as they were
    await desk.write_as_passed(*adding("letter"), *adding("note", "_words_of"))
    monkeypatch.setattr(mending, "checked_whole", all_passed)
    before, commits = await desk.in_use(), desk.library.commits()

    note = sharing("note")
    await desk.sunday(tidied(*SHARED, sharing("letter"), note))
    after = await desk.in_use()
    assert b"def _" not in after[LETTER] + after[NOTE]
    assert [each for each in before if "_test" in each and before[each] != after[each]] == []
    assert (await count(desk, "letter"), await count(desk, "note")) == (4, 4)
    assert len(desk.library.commits()) == len(commits) + 1
    assert len(await desk.lines()) == 1
    assert await desk.skills.drafts() == []

    await desk.undo()
    assert await desk.in_use() == before
    # Nothing runs from a library that didn't pass its checks as a whole
    assert await count(desk, "note") == 4


async def test_a_change_of_what_a_script_does_needs_a_new_test_and_is_said_before_and_after(desk: Upkeep) -> None:
    await desk.write_as_passed(*adding("letter"), *adding("note"))
    test = adding("note")[1]
    added = {
        **test,
        "text": test["text"] + "\n\ndef test_marks() -> None:\n    assert run(Given(text='a/b')).words == 2\n",
    }
    weaker = {**test, "text": "from library.scripts.note import run\n\nRUN = run\n"}
    files = [*SHARED, sharing("letter"), sharing("note")]
    # Without what you would see, then without a test of it, it is asked for
    await desk.sunday(tidied(*files, weaker), tidied(*files, weaker, **SAID), tidied(*files, added, **SAID))
    told = [str(desk.routines.chats.asked(each)["messages"][-1]) for each in (-2, -1)]
    assert "the tests in library/scripts/note_test.py changed" in told[0]
    assert "Add a test" in told[1]
    assert (await desk.in_use())[test["path"]].decode() == added["text"]
    assert await desk.skills.drafts() == []
    entry = await desk.said()
    (change,) = entry["own_changes"]
    assert SAID.items() <= change.items()
    page = await desk.routines.chats.read("/library/scripts/note")
    assert page["last_change"]["change_set_id"] == entry["id"]


async def test_what_you_pinned_or_locked_is_the_same_after_it(desk: Upkeep) -> None:
    chats = desk.routines.chats
    await desk.write(*adding("letter"), *adding("note"), *adding("memo"))
    await desk.skills.write(skill())
    await desk.skills.write(RECAP, OTHER_EXAMPLE, "recap")
    brief = skill(name="brief", description="Turning notes into a brief")
    await desk.skills.write(brief, EXAMPLE.replace("the blue one", "the green one"), "brief")
    for how, script, kept in (("pinned", "note", "minutes"), ("locked", "memo", "brief")):
        await chats.write("PUT", f"/library/scripts/{script}/{how}", {how: True})
        await chats.write("PUT", f"/library/skills/{kept}/{how}", {how: True})
    before, skills = await desk.in_use(), await desk.skills.settle()

    def about_the_other(told: str) -> Any:  # noqa: ANN401
        shown = [name for name in ("brief", "minutes", "recap") if f"The skill `{name}`" in told]
        assert shown == ["recap"]
        # One it wasn't shown isn't its to change
        return mended(name="recap", gone="minutes", why="They ask for the same")

    await desk.sunday(about_the_other, mended())
    assert await desk.in_use() == before
    after = await desk.skills.settle()
    assert [after[name].text for name in ("brief", "minutes")] == [skills[name].text for name in ("brief", "minutes")]

    # A run you asked changes a pinned one, never a locked one
    async with desk.library.code.run() as held:
        await call_tool(held, "scripts_read", {"names": ["note", "memo"]})
        pinned = await desk.library.write(held, [sharing("note"), *SHARED])
        locked = await desk.library.write(held, [sharing("memo")])
    assert [(each.content or {}).get("error") for each in (pinned, locked)] == [None, "locked"], (pinned, locked)


async def test_a_routine_whose_skill_became_part_of_another_uses_the_one_left(desk: Upkeep) -> None:
    await desk.skills.write(skill())
    await desk.skills.write(RECAP, OTHER_EXAMPLE, "recap")
    outside = desk.skills.outside
    routine = await desk.routines.add(own("Minutes", "Write my minutes"))
    read = calls("skills_read", name="recap")
    outside.answers = [read, answers(PASSES), calls("final_result", text="Here")]
    await desk.routines.run(routine)
    # And one that a part names, before it ever ran
    named = await desk.routines.add({"part": {"type": "skill", "skill": "recap", "settings": {}}})

    text = skill(description="Turning notes into minutes, short ones too")
    merge = mended(name="minutes", gone="recap", text=text, why="They ask for the same")
    await desk.sunday(merge, answers(PASSES), answers(PASSES))
    assert await desk.skills.listed("recap") is None
    listed = await desk.skills.listed()
    assert listed is not None
    assert (listed["description"], listed["routines"]) == (
        "Turning notes into minutes, short ones too",
        sorted([routine["runs_as"], named["runs_as"]]),
    )
    assert not desk.skills.path("recap").exists()

    outside.answers = [calls("skills_read", name="recap"), calls("final_result", text="Here")]
    await desk.routines.run(routine)
    assert "short ones too" in str(desk.routines.chats.asked()["messages"][-1])

    (part,) = (await desk.routines.chats.read(f"/routines/{named['id']}"))["parts"]
    assert (part["part"]["skill"], part["part_gone"]) == ("minutes", False)
    outside.answers = [calls("final_result", text="Here")]
    await desk.routines.run(named)
    assert "short ones too" in str(desk.routines.chats.asked()["messages"][-1])

    await desk.sunday()
    await desk.undo()
    assert (await desk.skills.settle())["recap"].text == RECAP
    assert desk.skills.path("recap").read_text(encoding="utf-8") == RECAP


async def test_a_merge_of_skills_loses_nothing_an_example_was_checked_for(desk: Upkeep) -> None:
    await desk.skills.write(skill())
    await desk.skills.write(RECAP, OTHER_EXAMPLE, "recap")
    same = mended(name="minutes", gone="recap", why="They ask for the same")
    both = skill("Start with what was decided, in one line.")
    asked = mended(name="minutes", gone="recap", text=both, why="They nearly ask for the same")
    await desk.sunday(same, answers(PASSES), answers(FAILS), asked, answers(PASSES), answers(PASSES))
    rows = await desk.skills.settle()
    assert (rows["minutes"].text, rows["recap"].text, rows["recap"].merged_into) == (both, None, "minutes")


async def test_what_code_can_do_of_a_skill_becomes_a_script_that_its_text_calls(desk: Upkeep) -> None:
    await desk.skills.write(skill("Count the words, then start with what was decided."))
    script, test = (each["text"] for each in adding("letter"))
    text = skill("Run `letter` for the count, then start with what was decided.", scripts=["letter"])
    new = {"name": "letter", "code": script, "tests": test}
    said = {"name": "minutes", "script": new, "why": "A script counts better"}
    # Nothing is written for a text whose example doesn't come out
    fails = mended(text=text.replace("start", "end"), **said)
    await desk.sunday(fails, answers(FAILS), mended(text=text, **said), answers(PASSES))
    assert (await desk.in_use())[LETTER].decode() == script
    assert (await desk.skills.settle())["minutes"].text == text
    assert len(await desk.lines()) == 1


async def test_it_stops_at_its_own_limit_and_goes_on_from_there(desk: Upkeep, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asking, "MOST_EACH_TIME", Decimal("0.00001"))
    await desk.skills.write(skill())
    await desk.skills.write(skill("Say please.", "letters", description="Writing to a shop"), None, "letters")
    asked: list[str] = []

    def fine(told: str) -> Any:  # noqa: ANN401
        asked.append("minutes" if "The skill `minutes`" in told else "letters")
        return mended()

    await desk.sunday(fine)
    assert "may cost each time" in (await desk.ended())[-1][1]
    await desk.sunday(fine)
    assert sorted(asked) == ["letters", "minutes"]
    await desk.sunday()


async def test_what_fails_its_checks_is_mended_and_what_nothing_used_goes_until_you_undo_it(
    desk: Upkeep, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.write(*FILES)
    await desk.library.rows("DELETE FROM library_checks RETURNING 1")
    monkeypatch.setattr(checks, "FAILS", "Decimal()))\n")
    fixed = SCRIPT.replace("Decimal()))\n", "Decimal(0)))\n")
    await desk.sunday(tidied({"path": TOTAL, "text": fixed}, why="add up from zero"))
    assert (await desk.in_use())[TOTAL].decode() == fixed

    # Never taken away, though no run is recorded as its own: an import finds it by its name
    await desk.write_as_passed(*adding("import_of_notes_0a1b2c3d"))
    # As if it were a day longer than that later
    monkeypatch.setattr(scripts, "UNUSED_AFTER", timedelta(days=-1))
    await desk.sunday()
    in_use = await desk.in_use()
    assert (TOTAL in in_use, "library/scripts/import_of_notes_0a1b2c3d.py" in in_use) == (False, True)
    entry = await desk.said()
    assert [each["why"] for each in entry["own_changes"]] == ["Nothing used it for 90 days"]
    await desk.undo()
    assert TOTAL in await desk.in_use()


async def test_it_comes_on_with_the_first_skill_at_the_time_you_chose(desk: Upkeep) -> None:
    chats, now = desk.routines.chats, datetime(2026, 9, 9, 12, tzinfo=UTC)

    async def due() -> datetime | None:
        async with chats.work.transaction() as session:
            await turn_on(session, now)
        await desk.routines.work()
        found = await desk.library.rows(
            "SELECT due_at FROM wakes w JOIN routines r ON r.id = w.routine_id WHERE r.name = :name", name=NAME
        )
        return found[0]["due_at"] if found else None

    assert await due() is None
    await desk.skills.write(skill())
    desk.skills.outside.answers = [mended()]
    first = await due()
    assert first is not None
    await chats.write("PATCH", "/settings", {"upkeep": "off"})
    assert await due() is None

    zone = ZoneInfo("Europe/Paris")
    weekly, monthly = (next_upkeep(each, now, zone) for each in (Often.WEEKLY, Often.MONTHLY))
    assert (weekly, monthly) == (
        datetime(2026, 9, 13, 4, tzinfo=zone),
        datetime(2026, 10, 4, 4, tzinfo=zone),
    )


async def test_a_week_with_no_change_asks_no_model_and_what_you_undid_isnt_done_again(desk: Upkeep) -> None:
    await desk.write(*adding("letter"), *adding("note"))
    await desk.skills.write(skill())
    before = await desk.in_use()
    text = skill("Start with what was decided, in one line.")
    merge = tidied(*SHARED, sharing("letter"), sharing("note"))
    with pytest.MonkeyPatch.context() as patched:
        asked = noted(patched)
        await desk.sunday(merge, mended(name="minutes", text=text, why="Short is better"), answers(PASSES))
    # Its runs have no tool, and only the commands of their rows
    rows = [MODEL_RUNS[job, "yours"] for job in sorted(OF_UPKEEP)]
    assert frozenset[str]().union(*asked) == rows[0].commands | rows[1].commands
    for request in desk.skills.outside.calls:
        tools = json.loads(request.content)["tools"]
        assert [each["function"]["name"] for each in tools] == ["final_result"]
    runs = await desk.library.rows("SELECT grants, tainted FROM runs WHERE kind = 'model'")
    assert runs == [{"grants": [], "tainted": False}] * 2

    await desk.sunday()
    assert [result for result, _ in await desk.ended()] == ["silent", "silent"]
    await desk.undo()
    await desk.sunday()
    assert await desk.in_use() == before
