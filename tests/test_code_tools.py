"""The tools that work with code and files (tech §1.4, §1.7, §1.8), on the sandbox's service."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.workspaces.tidying import tidy
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import rows
from tests.chat_desk import ChatDesk, chat_desk
from tests.code_desk import CodeDesk, code_desk
from tests.fake_openrouter import calls, says
from tests.items import item, space
from tests.run_rows import AGENT_RUNS, REACHES
from tests.sandbox_desk import python

_WITHIN_SECONDS = 20
_SUM = "print(sum(float(line.split(',')[1]) for line in open('rates.csv')))"


@pytest.fixture
async def chats(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


@pytest.fixture
async def desk(
    settings: JessSettings, chats: ChatDesk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[CodeDesk]:
    limits = {"max_mb": 1, "max_total_mb": 2}
    async with code_desk(settings, chats.work, chats.models.secrets, tmp_path, monkeypatch, limits) as desk:
        yield desk


async def _task(work: Work, title: str = "Compare the rates") -> UUID:
    async with work.transaction() as session:
        return (await item(session, title, space_id=await space(session, title))).id


async def test_a_chat_sums_a_file_you_added_with_code_and_show_work_has_both(desk: CodeDesk, chats: ChatDesk) -> None:
    source_id = await desk.source(b"march,3.5\napril,4\n", "rates.csv")
    chats.outside.answers = [
        calls("files_add", source_id=str(source_id), path="rates.csv"),
        calls("code_run", language="python", code=_SUM),
        says("It comes to 7.5"),
    ]
    chat = await chats.talk("What do the rates add up to?")
    added, ran = chat["messages"][-1]["work"]["tools"]
    assert (added["status"], added["code"], added["output"]) == ("done", None, None)
    assert (ran["status"], ran["code"], ran["output"]) == ("done", _SUM, "7.5")
    # The model reads it as someone else's: the file is
    assert "7.5" in str(chats.asked()["messages"])
    assert "<<outside " in str(chats.asked()["messages"][-1])


async def test_a_task_s_files_are_there_for_its_next_run_with_what_they_were_made_of(desk: CodeDesk) -> None:
    task = await _task(desk.work)
    async with desk.run(task) as first:
        ran = await desk.python(first, "open('mine.txt', 'w').write('clean'); print('made')")
        assert (ran.content["printed"], ran.content["changed"]) == ("made\n", ["mine.txt"])
        # Its own code, on nothing anyone else wrote
        assert not await desk.tainted(first)
        source_id = await desk.source(b"march,3.5\n", "rates.csv")
        assert (
            await call_tool(first, "files_add", {"source_id": str(source_id), "path": "in/rates.csv"})
        ).status == "done"
        assert await desk.tainted(first)
    async with desk.run(task) as second:
        assert not await desk.tainted(second)
        read = await call_tool(second, "files_read", {"path": "in/rates.csv"})
        assert "march,3.5" in read.content["text"]
        assert await desk.tainted(second)
        assert source_id in [each["source_id"] for each in await rows(desk.work, "run_sources", second.id)]
        # What a program deletes is gone, and the folder with it
        gone = await desk.python(second, "import shutil; shutil.rmtree('in')")
        assert "in/rates.csv" in gone.content["changed"][0]
        assert [each.name for each in desk.folder().iterdir()] == ["mine.txt"]
    async with desk.run(await _task(desk.work, "Something else")) as other:
        assert (await call_tool(other, "files_list", {})).content["files"] == []


@pytest.mark.parametrize("task_has_files", [False, True])
async def test_a_chat_keeps_its_files_once_it_is_about_a_task(
    desk: CodeDesk, chats: ChatDesk, *, task_has_files: bool
) -> None:
    closed, task = await _task(desk.work, "Closed"), await _task(desk.work)
    async with desk.run(closed) as held:
        assert (await call_tool(held, "items_complete", {"item_id": str(closed)})).status == "done"
    if task_has_files:
        async with desk.run(task) as held:
            await call_tool(held, "files_write", {"path": "before.txt", "text": "before"})
    chats.outside.answers = [
        calls("files_write", path="a.txt", text="rates"),
        calls("items_change", item_id=str(task), title="Compare the rates again"),
        says("Noted"),
        calls("files_read", path="a.txt"),
        says("Rates"),
    ]
    chat = await chats.talk("Write this down, and note it on my task", item_ids=[str(closed)])
    chat = await chats.talk("What did it say?", chat["id"])
    assert str(task) in [each["id"] for each in chat["items"]]
    (read,) = chat["messages"][-1]["work"]["tools"]
    assert (read["tool"], read["status"]) == ("files_read", "done")
    # The task's next run has them too, unless it had its own
    async with desk.run(task) as held:
        files = (await call_tool(held, "files_list", {})).content["files"]
    assert ["before.txt" if task_has_files else "a.txt"] == [each["path"] for each in files]


async def test_neither_a_name_nor_a_link_leads_out_of_the_folder_either_way(desk: CodeDesk, tmp_path: Path) -> None:
    outside = tmp_path / "yours"
    outside.mkdir()
    (outside / "secret.txt").write_text("yours")
    async with desk.run() as held:
        await call_tool(held, "files_write", {"path": "a.txt", "text": "a"})
        for name, to in (("linked", outside), ("one", outside / "secret.txt")):
            (desk.folder() / name).symlink_to(to)
        seen = await desk.python(held, "import os; print(sorted(os.listdir())); os.symlink('/etc/passwd', 'back')")
        assert seen.content["printed"] == "['a.txt']\n"
        assert sorted(seen.content["refused"]) == ["back", "linked", "one"]
        assert not (desk.folder() / "back").is_symlink()

        refused = [
            await call_tool(held, "files_write", {"path": path, "text": "x"})
            for path in ("../yours/secret.txt", str(outside / "new"), "linked/secret.txt", "one")
        ]
        assert [each.content["error"] for each in refused] == ["invalid_arguments"] * 2 + ["name_taken"] * 2
        assert (await call_tool(held, "files_read", {"path": "one"})).content["error"] == "not_found"
    assert [each.name for each in outside.iterdir()] == ["secret.txt"]
    assert (outside / "secret.txt").read_text() == "yours"


async def test_files_go_two_weeks_after_their_last_use_or_when_the_task_closes(desk: CodeDesk) -> None:
    kept, closed = await _task(desk.work, "Kept"), await _task(desk.work, "Closed")
    for task in (kept, closed):
        async with desk.run(task) as held:
            await call_tool(held, "files_write", {"path": "a.txt", "text": "a"})
    async with desk.run(closed) as held:
        assert (await call_tool(held, "items_complete", {"item_id": str(closed)})).status == "done"
    now = datetime.now(UTC)
    left = []
    for days in (1, 13, 15):
        async with desk.work.transaction() as session:
            await tidy(session, now + timedelta(days=days))
            query = text("SELECT item_id FROM workspaces")
            left.append((list((await session.execute(query)).scalars()), len(list(desk.root.iterdir()))))
    assert left == [([kept], 1), ([kept], 1), ([], 0)]


async def test_past_its_room_a_task_keeps_what_it_had_and_asks_you(desk: CodeDesk) -> None:
    async with desk.run() as held:
        await call_tool(held, "files_write", {"path": "a.txt", "text": "a"})
        # Two files, as one alone is over what a run may write
        ran = await desk.python(held, "for n in 'bc': open(n, 'wb').write(b'0' * 700_000)")
        assert (ran.content["files_kept"], ran.content["changed"]) == (False, [])
        assert [each.name for each in desk.folder().iterdir()] == ["a.txt"]
        (_, call) = await rows(desk.work, "tool_calls", held.id)
        async with desk.work.transaction() as session:
            query = text("SELECT kind, payload->>'title' FROM decisions WHERE id = :id")
            card = (await session.execute(query, {"id": call["decision_id"]})).one()
        assert tuple(card) == ("proposals.workspace_room", "Give my working files more room?")


async def _fill_all(desk: CodeDesk) -> None:
    async with desk.run() as held:
        await call_tool(held, "files_write", {"path": "a.txt", "text": "a"})
    async with desk.work.transaction() as session:
        await session.execute(text("UPDATE workspaces SET size_bytes = 2 * 1024 * 1024"))


async def test_a_new_task_asks_you_to_write_but_not_to_read_when_all_files_together_are_full(desk: CodeDesk) -> None:
    await _fill_all(desk)
    async with desk.run() as another:
        assert (await call_tool(another, "files_list", {})).content["files"] == []
        assert (await call_tool(another, "files_read", {"path": "a.txt"})).content["error"] == "not_found"
        refused = await call_tool(another, "files_write", {"path": "a.txt", "text": "a"})
        assert refused.content["error"] == "no_room"
        *read, wrote = await rows(desk.work, "tool_calls", another.id)
        assert [each["decision_id"] for each in read] == [None, None]
        assert wrote["decision_id"] is not None


async def test_a_sub_run_is_refused_more_room_and_asks_you_nothing(desk: CodeDesk) -> None:
    await _fill_all(desk)
    async with desk.run(trigger="run") as held:
        refused = await call_tool(held, "files_write", {"path": "a.txt", "text": "a"})
    assert (refused.status, refused.content["error"]) == ("refused", "no_room")
    async with desk.work.transaction() as session:
        assert (await session.execute(text("SELECT count(*) FROM decisions"))).scalar_one() == 0


async def test_a_chat_s_code_starts_at_once_with_every_background_place_taken(desk: CodeDesk, chats: ChatDesk) -> None:
    started = asyncio.Event()

    async def note(_: bytes) -> None:
        started.set()

    busy = "import os, time; os.write(int(os.environ['JESS_CHANNEL']), b'on\\n'); time.sleep(60)"
    working = asyncio.create_task(desk.sandbox.jess.run(python(busy), for_chat=False, on_message=note))
    waiting = asyncio.create_task(desk.sandbox.jess.run(python("print('late')"), for_chat=False))
    try:
        await asyncio.wait_for(started.wait(), _WITHIN_SECONDS)
        chats.outside.answers = [calls("code_run", language="python", code="print(1 + 1)"), says("2")]
        chat = await chats.talk("What is 1 + 1?")
        assert chat["messages"][-1]["work"]["tools"][0]["output"] == "2"
        assert not working.done()
        assert not waiting.done()
    finally:
        for each in (working, waiting):
            each.cancel()
        await asyncio.gather(working, waiting, return_exceptions=True)


async def test_a_result_is_kept_with_its_task_and_is_no_word_of_yours(desk: CodeDesk) -> None:
    task = await _task(desk.work)
    async with desk.run(task) as held:
        await call_tool(held, "files_write", {"path": "report.md", "text": "All fine"})
        asked = {"path": "report.md", "name": "Report.md", "item_id": str(task)}
        assert (await call_tool(held, "files_keep", asked)).status == "done"
        (kept,) = (await call_tool(held, "files_list", {})).content["kept"]
        assert "Report.md" in kept["name"]


async def test_a_file_that_is_there_already_is_kept_with_each_task_that_keeps_it(desk: CodeDesk) -> None:
    source_id = await desk.source(b"All fine", "yours.md")
    for task in (await _task(desk.work, "One"), await _task(desk.work, "Two")):
        async with desk.run(task) as held:
            await call_tool(held, "files_write", {"path": "report.md", "text": "All fine"})
            asked = {"path": "report.md", "name": "Report.md", "item_id": str(task)}
            for _ in range(2):
                assert (await call_tool(held, "files_keep", asked)).status == "done"
            kept = (await call_tool(held, "files_list", {})).content["kept"]
        assert [each["source_id"] for each in kept] == [str(source_id)]


@pytest.mark.parametrize(
    "trigger", [name for name, tools in AGENT_RUNS.items() if tools and "code_run" in tools and name != "wake"]
)
async def test_no_run_with_jess_s_tools_gets_the_open_web(desk: CodeDesk, trigger: str) -> None:
    async with desk.run(trigger=trigger) as held:
        anywhere = [
            await desk.python(held, "print(1)", hosts=[host]) for host in ("*", "https://a.example", "*.example.com")
        ]
        assert {each.content["error"] for each in anywhere} == {"invalid_arguments"}
        # Nor a host you didn't allow, and a sub-run none at all
        refused = await desk.python(held, "print(1)", hosts=["api.example.com"])
        may_reach = REACHES.keys() <= held.grants
        assert refused.content["error"] == ("host_not_allowed" if may_reach else "no_way_out")
        assert may_reach == (trigger != "run")
