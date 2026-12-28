"""The script library and its tools (tech §4.6): nothing runs before it passed, and what changes it is undone with the turn."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands import COMMANDS, Actor, execute, undo
from jess.commands.library.changing import ClaimedChangeError, KeepFiles
from jess.commands.library.recorded import NotCheckedError, UsedSinceError
from jess.commands.runs.leases import finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.data_repo import DataRepo
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from jess.tools.registry import TOOLS
from tests.brain_desk import data_folder
from tests.chat_desk import ChatDesk, chat_desk
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, says
from tests.items import item, space
from tests.library_desk import (
    AMOUNTS,
    FAILS,
    FILES,
    SCRIPT,
    TOTAL,
    LibraryDesk,
    library_desk,
    on_a_new_server,
    still_runs,
)

_ENDED = Outcome(result=RunResult.SILENT, output="Done")


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def chats(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


@pytest.fixture
async def desk(
    request: pytest.FixtureRequest,
    settings: JessSettings,
    chats: ChatDesk,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[LibraryDesk]:
    """With the real checks for the tests marked so, and a stand-in for the others."""
    real = getattr(request, "param", None) == "real"
    root = settings.data.root
    assert root is not None
    async with (
        code_desk(settings, chats.work, chats.models.secrets, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch, real_checks=real) as desk,
    ):
        yield desk


@pytest.mark.parametrize("desk", ["real"], indirect=True)
async def test_a_script_is_written_on_the_shared_helper_run_and_undone_with_its_turn(
    desk: LibraryDesk, chats: ChatDesk
) -> None:
    chats.outside.answers = [
        calls("scripts_find", words="add up amounts of money"),
        calls("scripts_write", files=FILES, why="add up amounts"),
        calls("items_create", title="Pay the total"),
        calls("scripts_run", name="total", given={"amounts": ["1.234,50 €", "0,50"]}),
        says("It comes to 1235"),
    ]
    chat = await chats.talk("What do these add up to? Keep how you do it")
    found, wrote, _, ran = chat["messages"][-1]["work"]["tools"]
    assert {each["status"] for each in (found, wrote, ran)} == {"done"}, wrote
    # The model was shown the helper before it wrote its own
    assert "read_amount(" in str(chats.asked(-4)["messages"][-1])
    assert '"total":"1235.00"' in str(chats.asked()["messages"][-1]).replace(" ", "").replace("\\", "")
    (row,) = await desk.rows("SELECT * FROM runs WHERE script = 'total'")
    assert (row["result"], row["kind"], row["tainted"]) == ("deliver", "script", False)
    assert "1235.00" in row["output"]
    assert desk.path(TOTAL).read_text() == SCRIPT

    # The next conversation knows it from the start, and one that works in it is told how often it ran
    chats.outside.answers = [says("Yes")]
    await chats.talk("Do you have a script for sums?")
    assert "- total: Adds up amounts written in any common way." in str(chats.asked()["messages"][0])

    (turn,) = await desk.rows("SELECT change_set_id FROM runs WHERE id = :id", id=row["parent_run_id"])
    async with desk.code.work.transaction() as session:
        await undo(session, turn["change_set_id"], actor=Actor.YOU)
    assert not desk.path(TOTAL).exists()
    assert TOTAL not in (await desk.library()).in_use
    assert await desk.rows("SELECT id FROM items WHERE title = 'Pay the total'") == []
    async with desk.code.run() as held:
        assert (await desk.run(held, amounts=[])).content["error"] == "not_found"


async def test_a_second_script_is_written_on_the_helper_the_first_one_uses(desk: LibraryDesk, chats: ChatDesk) -> None:
    async with desk.code.run() as held:
        await desk.write(held, FILES)
    script = SCRIPT.replace("Adds up", "Finds the largest of").replace("sum(", "max(").replace(", Decimal())", ")")
    largest = [
        {"path": "library/scripts/largest.py", "text": script},
        {
            "path": "library/scripts/largest_test.py",
            "text": FILES[1]["text"].replace("scripts.total", "scripts.largest"),
        },
    ]
    chats.outside.answers = [
        calls("scripts_find", words="largest amount"),
        calls("scripts_read", names=["total", AMOUNTS]),
        calls("scripts_write", files=largest, why="find the largest amount"),
        says("Kept"),
    ]
    await chats.talk("Which of these is the largest? Keep how you do it")
    assert "read_amount(" in str(chats.asked(-3)["messages"][-1])
    async with desk.code.run() as held:
        read = await call_tool(held, "scripts_read", {"names": [AMOUNTS]})
        users = [path for path in read.content["files"][0]["used_by"] if not path.endswith("_test.py")]
        assert users == ["library/scripts/largest.py", TOTAL]


async def test_what_fails_its_checks_changes_nothing_and_never_runs(desk: LibraryDesk) -> None:
    before = await desk.library()
    async with desk.code.run() as held:
        refused = await desk.write(held, [{**FILES[0], "text": SCRIPT + FAILS}, FILES[1]])
        assert (refused.content["error"], refused.content["problems"]) == ("checks_failed", [TOTAL])
        assert (await desk.run(held, amounts=[])).content["error"] == "not_found"
    assert (await desk.library()).in_use == before.in_use
    assert not desk.path(TOTAL).exists()
    # Whatever calls the command: no check passed for what it would make
    async with desk.code.work.transaction() as session:
        with pytest.raises(NotCheckedError):
            await execute(session, KeepFiles(files={TOTAL: SCRIPT}, summary="slip in"), actor=Actor.JESS)


async def test_a_change_by_hand_that_fails_is_kept_out_of_use_and_the_last_good_version_runs(desk: LibraryDesk) -> None:
    async with desk.code.run() as held:
        assert (await desk.write(held, FILES)).status == "done"
        desk.path(TOTAL).write_text(SCRIPT + FAILS)
        # Another one, which is fine, isn't held up by it
        better = desk.path(AMOUNTS).read_text() + "\n# Mine\n"
        desk.path(AMOUNTS).write_text(better)
        ran = await desk.run(held, amounts=["1,50", "2"])
        assert ran.content["answer"] == {"total": "3.50"}, ran
        read = await call_tool(held, "scripts_read", {"names": ["total"]})
        shown = read.content["files"][0]
        assert (shown["text"], shown["users_edit"], shown["problem"]) == (SCRIPT, SCRIPT + FAILS, TOTAL)
    library = await desk.library()
    assert (library.in_use[TOTAL], library.in_use[AMOUNTS]) == (SCRIPT.encode(), better.encode())
    assert desk.path(TOTAL).read_text() == SCRIPT + FAILS
    # Mended by hand: in use at the next look
    desk.path(TOTAL).write_text(SCRIPT + "\n# Mine\n")
    async with desk.code.run() as held:
        assert (await desk.run(held, amounts=[])).status == "done"
    assert (await desk.library()).in_use[TOTAL].endswith(b"# Mine\n")


async def test_a_run_writes_over_only_what_it_read_as_it_is_now(desk: LibraryDesk) -> None:
    async with desk.code.run() as first:
        assert (await desk.write(first, FILES)).status == "done"
        # What it wrote itself, it knows
        assert (await desk.write(first, [{**FILES[0], "text": SCRIPT + "\n# 2\n"}])).status == "done"
    async with desk.code.run() as second:
        change = [{**FILES[0], "text": SCRIPT + "\n# 3\n"}]
        assert (await desk.write(second, change)).content["error"] == "read_first"
        await call_tool(second, "scripts_read", {"names": ["total"]})
        desk.path(TOTAL).write_text(SCRIPT + "\n# Mine\n")
        assert (await desk.write(second, change)).content["error"] == "read_first"
        await call_tool(second, "scripts_read", {"names": ["total"]})
        assert (await desk.write(second, change)).status == "done"
        # A version of before is still there to put back
        read = (await call_tool(second, "scripts_read", {"names": ["total"]})).content
        past = await call_tool(second, "scripts_read", {"names": ["total"], "version": read["versions"][-1]["id"]})
        assert past.content["files"][0]["text"] == SCRIPT


async def test_a_new_script_is_answered_with_those_that_look_like_it(desk: LibraryDesk) -> None:
    async with desk.code.run() as held:
        await desk.write(held, FILES)
        other = [
            {
                "path": each["path"].replace("total", "total_amounts"),
                "text": each["text"].replace("scripts.total", "scripts.total_amounts"),
            }
            for each in FILES
        ]
        wrote = await desk.write(held, other)
        assert [each["name"] for each in wrote.content["near"]][:1] == ["total"]


async def test_after_outside_words_a_change_waits_and_what_is_in_use_stays(desk: LibraryDesk) -> None:
    async with desk.code.run() as held:
        source_id = await desk.code.source(b"march,3.5\n", "rates.csv")
        await call_tool(held, "files_add", {"source_id": str(source_id), "path": "rates.csv"})
        assert (await desk.write(held, FILES)).content["error"] == "say_what_changes"
        said = {"different": "It adds up", "before": "Nothing", "after": "3.75"}
        waits = await desk.write(held, FILES, **said)
        assert waits.content["waits"] is not None
        assert (await desk.run(held, amounts=[])).content["error"] == "not_found"
        # Nor by the command itself
        async with held.work(frozenset({"library.keep"})).transaction() as session:
            with pytest.raises(ClaimedChangeError):
                await execute(session, KeepFiles(files={TOTAL: SCRIPT}, summary="slip in"), actor=Actor.JESS)
    assert not desk.path(TOTAL).exists()
    (draft,) = await desk.rows("SELECT from_outside FROM library_drafts")
    assert draft["from_outside"] is True


async def test_what_each_run_did_is_a_row_and_a_script_of_one_space_runs_there_alone(desk: LibraryDesk) -> None:
    async with desk.code.work.transaction() as session:
        home, work = await space(session, "Home"), await space(session, "Work")
        there = (await item(session, "Add up", space_id=home)).id
        elsewhere = (await item(session, "Compare", space_id=work)).id
    async with desk.code.run(there) as held:
        assert (await desk.write(held, FILES, space_id=str(home))).status == "done"
        assert (await desk.run(held, amounts=["1"])).content["answer"] == {"total": "1"}
        broke = await desk.run(held, amounts=["not an amount"])
        assert (broke.status, broke.content["answer"], broke.content["exit_code"]) == ("done", None, 1)
        # It never ran: what it was given isn't what it takes
        assert (await desk.run(held, amounts=3)).content["bad_input"]
        listed = (await call_tool(held, "scripts_find", {"words": "total amounts"})).content["modules"]
        (found,) = [each for each in listed if each["name"] == "total"]
        assert (found["ran"], found["failed"]) == (2, 1)
    async with desk.code.run(elsewhere) as held:
        assert (await desk.run(held, amounts=[])).content["error"] == "other_space"
        listed = (await call_tool(held, "scripts_find", {})).content["modules"]
        assert "total" not in [each["name"] for each in listed]


async def test_undoing_a_helper_something_uses_since_is_refused(desk: LibraryDesk) -> None:
    helper = "library/shared/halves.py"
    files = [
        {"path": helper, "text": '"""Halves."""\n\nHALF = 2\n'},
        {"path": helper.replace(".py", "_test.py"), "text": '"""Its tests."""\n'},
    ]
    async with desk.code.run() as first:
        assert (await desk.write(first, files)).status == "done"
        await finish(first, _ENDED)
    async with desk.code.run() as second:
        uses = {
            **FILES[0],
            "text": SCRIPT.replace("from library", "from library.shared.halves import HALF\nfrom library", 1),
        }
        assert (await desk.write(second, [uses, FILES[1]])).status == "done"
    assert first.fence.change_set_id is not None
    async with desk.code.work.transaction() as session:
        with pytest.raises(UsedSinceError):
            await undo(session, first.fence.change_set_id, actor=Actor.YOU)
    assert desk.path(helper).exists()


async def test_going_back_to_a_time_and_a_restore_bring_a_library_that_works(desk: LibraryDesk, tmp_path: Path) -> None:
    repo, before, after = DataRepo(desk.data), tmp_path / "before.bundle", tmp_path / "after.bundle"
    await desk.library()
    await asyncio.to_thread(repo.write_bundle, before)
    async with desk.code.run() as held:
        await desk.write(held, FILES)
    then, seed = datetime.now(UTC), len((await desk.library()).in_use) - len(FILES)
    await asyncio.to_thread(repo.write_bundle, after)

    # The host tools put the database and the files back as they were at the same time
    desk.path(TOTAL).unlink()
    await asyncio.to_thread(replace(repo, clock=lambda: then + timedelta(hours=1)).save)
    await asyncio.to_thread(repo.go_back, then + timedelta(minutes=1))
    await still_runs(desk)
    await asyncio.to_thread(on_a_new_server, desk.data, after)
    await still_runs(desk)

    # A database newer than the files: what no history holds is gone, and the rest works
    await asyncio.to_thread(on_a_new_server, desk.data, before)
    async with desk.code.run() as held:
        assert (await desk.run(held, amounts=[])).content["error"] == "not_found"
        assert len((await desk.library()).in_use) == seed
        assert (await desk.write(held, FILES)).status == "done"
    await still_runs(desk)


def test_no_run_writes_the_library_but_by_these_tools() -> None:
    writes = {name for name in COMMANDS if name.startswith("library.")}
    assert writes == {"library.keep", "library.keep_draft", "library.drop_draft", "library.use_draft"}
    assert {name: each.commands & writes for name, each in TOOLS.items() if each.commands & writes} == {
        "scripts_write": {"library.keep", "library.keep_draft"}
    }
