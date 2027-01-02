"""Going through an import (features §4b, tech §4.8, D177): a part at a time, however much there is."""

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_openrouter import calls
from tests.import_desk import zipped
from tests.importing_desk import Always, GoingThrough, going_through, rows, task

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")

COLUMNS = {"title": "name", "due": "when"}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoingThrough]:
    async with going_through(settings, database, user_id, tmp_path, monkeypatch) as going:
        yield going


async def parts(desk: GoingThrough) -> list[dict[str, Any]]:
    import_id = (await desk.importing.desk.run("SELECT max(id::text) FROM imports")).scalar_one()
    return await desk.get(f"/api/imports/{import_id}/parts")


# Five parts: three wait for an answer at a time, so the last two start only as you answer
async def test_a_dump_of_170_files_is_gone_through_a_part_at_a_time(desk: GoingThrough) -> None:
    files = {f"lists/{number:03}.md": f"Thing {number} to do".encode() for number in range(169)}
    desk.parts, desk.left_out = {("lists/",): "tasks"}, ("cache.txt",)
    import_id = await desk.start(files | {"cache.txt": b"old"})
    there = await parts(desk)
    assert len(there) == 5
    # Those that wait, and one that is ahead of none: the runs stop until you answer
    assert (len(await desk.cards()), len(desk.told)) == (3, 3)
    for number in range(len(there)):
        cards = await desk.cards()
        assert len(cards) == min(3, len(there) - number)
        assert len(desk.told) == min(len(there), number + 3)
        await desk.answer(cards[0], yes=number > 0)
    # No run was told of more than its part
    seen = [{path for path in files if f"{path}:\n" in told} for told in desk.told]
    assert [len(each) for each in seen] == [each["pieces"] for each in there]
    assert set().union(*seen) == set(files)
    assert max(map(len, seen)) == 40
    assert await desk.decided(import_id) == {"refused": 40, "kept": 129, "left_out": 1}
    assert len(await desk.titles()) == 129
    assert (await desk.get(f"/api/imports/{import_id}"))["going"] == "done"
    # What came over, offered as a task once
    (card,) = await desk.cards("imports.cleanup")
    await desk.answer(card)
    assert (await desk.titles())[-1] == "Clean up Old notes"


async def test_100_rows_are_read_with_one_call_about_their_columns(desk: GoingThrough) -> None:
    desk.parts, desk.tables = {("tasks.json",): "tasks"}, {"tasks.json": COLUMNS}
    import_id = await desk.start({"tasks.json": rows(100)})
    while cards := await desk.cards():
        await desk.answer(cards[0])
    assert (len(desk.models.calls), len(desk.told)) == (1, 0)
    assert await desk.decided(import_id) == {"kept": 100}
    query = "SELECT count(*) FROM items WHERE due = '2027-03-04' AND origin_kind = 'import' AND tainted"
    assert (await desk.importing.desk.run(query)).scalar_one() == 100


async def test_your_answers_are_told_to_the_next_part_and_change_what_keep_makes(desk: GoingThrough) -> None:
    files = {f"{name}.md": name.encode() for name in "abcd"}
    desk.parts = {(name,): "tasks" for name in files}
    pause = {"label": "Pause it", "changes": [{"tasks": [0], "someday": True}]}
    desk.questions = [{"title": "Is this still going?", "options": [{"label": "Yes"}, pause]}]
    await desk.start(files)
    card = (await desk.cards())[0]
    (question,) = (await desk.part(card))["questions"]
    answered = await desk.write("POST", f"/api/imports/questions/{question['id']}/answer", {"option": 1})
    assert answered.json()["value"]["things"][0]["becomes"]["someday"] is True
    await desk.answer(card)
    assert (await desk.importing.desk.run("SELECT status FROM items")).scalars().all() == ["paused"]
    assert ["Is this still going? Pause it" in told for told in desk.told] == [False, False, False, True]


async def test_a_thing_is_skipped_and_taken_back_and_one_undo_takes_back_the_whole_part(desk: GoingThrough) -> None:
    desk.parts = {("a.md", "b.md", "c.md"): "tasks"}
    desk.read = lambda number, path: task(number, f"Do {path}", project="Home", steps=["First"], labels=["old"])
    import_id = await desk.start({"a.md": b"A", "b.md": b"B", "c.md": b"C"})
    (card,) = await desk.cards()
    things = (await desk.part(card))["things"]
    for thing, skipped in ((things[0], True), (things[1], True), (things[1], False)):
        done = await desk.write("PUT", f"/api/imports/things/{thing['id']}/skipped", {"skipped": skipped})
        assert done.status_code == 200, done.text
    change_set = await desk.answer(card)
    assert sorted(await desk.titles()) == ["Do b.md", "Do c.md", "First", "First", "Home"]
    assert await desk.decided(import_id) == {"kept": 2, "refused": 1}
    undone = await desk.write("POST", f"/api/activity/{change_set}/undo", {})
    assert undone.status_code == 200, undone.text
    assert await desk.titles() == []
    assert await desk.decided(import_id) == {None: 3}
    assert len(await desk.cards()) == 1


async def test_a_worker_killed_in_a_part_repeats_that_part_only(desk: GoingThrough) -> None:
    desk.parts = {("a.md",): "tasks", ("b.md",): "tasks"}
    whole, gate = desk.models.answers[0], asyncio.Event()
    cut = calls("final_result", gate=gate, tasks=[task(0, "Do b.md")])
    desk.models.answers = [whole, whole, cut]
    # Read first, so that the wait is for the runs alone
    import_id = await desk.importing.add({"dump.zip": zipped({"a.md": b"A", "b.md": b"B"})})
    working = asyncio.create_task(desk.go(import_id))
    await asyncio.wait_for(cut.asked.wait(), 20)
    # Its worker is gone, and its lease with it
    run = desk.importing.desk.run
    gone = "UPDATE runs SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE status = 'running'"
    await run(f"{gone} AND lease_expires_at IS NOT NULL")
    desk.models.answers = Always(whole)
    gate.set()
    assert (await working).status_code == 200
    await run("UPDATE import_parts SET next_try_at = now() WHERE next_try_at IS NOT NULL")
    await desk.look_after()
    assert [("a.md:\n" in told, "b.md:\n" in told) for told in desk.told] == [(True, False), (False, True)]
    assert (await run("SELECT count(*) FROM decisions WHERE kind = 'imports.part'")).scalar_one() == 2
    assert [each["state"] for each in await parts(desk)] == ["asked", "asked"]


async def test_a_failed_part_waits_and_is_taken_up_again(desk: GoingThrough) -> None:
    desk.parts = {("a.md",): "tasks"}
    whole = desk.models.answers
    desk.models.answers = [whole[0], 402]
    import_id = await desk.start({"a.md": b"A"})
    assert (await desk.get(f"/api/imports/{import_id}"))["stuck_why"]
    assert await desk.cards() == []
    desk.models.answers = whole
    await desk.importing.desk.run("DELETE FROM model_rests")
    await desk.importing.desk.run("UPDATE import_parts SET next_try_at = now()")
    await desk.look_after()
    assert len(await desk.cards()) == 1
    assert len(desk.grouped) == 1


async def test_going_on_after_a_failed_grouping_starts_it_at_once(desk: GoingThrough) -> None:
    desk.parts = {("a.md",): "tasks"}
    whole = desk.models.answers
    desk.models.answers = [402]
    import_id = await desk.start({"a.md": b"A"})
    assert (await desk.go(import_id, "pause")).status_code == 200
    desk.models.answers = whole
    await desk.importing.desk.run("DELETE FROM model_rests")
    await desk.go(import_id, "go_on")
    assert len(await desk.cards()) == 1


async def test_paused_it_waits_and_stopped_its_cards_go(desk: GoingThrough) -> None:
    files = {f"{name}.md": name.encode() for name in "abcde"}
    desk.parts = {(name,): "tasks" for name in files}
    import_id = await desk.start(files)
    assert (await desk.go(import_id, "pause")).status_code == 200
    await desk.answer((await desk.cards())[0])
    assert len(desk.told) == 3
    await desk.go(import_id, "go_on")
    assert (len(desk.told), len(await desk.cards())) == (4, 3)
    await desk.go(import_id, "stop")
    assert await desk.cards() == []
    # For good
    again = await desk.go(import_id)
    assert (again.status_code, again.json()["error"]) == (409, "not_going")


async def test_a_task_you_have_isnt_added_again(desk: GoingThrough) -> None:
    space = desk.importing.desk.space
    body = {"title": "Task number 0", "space_id": space}
    assert (await desk.write("POST", "/api/items", body)).is_success
    assert (await desk.write("POST", "/api/items", {"title": "Renew the passport", "space_id": space})).is_success
    listed = b'[{"name": "Task number 0", "when": "2027-03-04"}, {"name": "Renew passport", "when": ""}]'
    desk.parts, desk.tables = {("tasks.json",): "tasks"}, {"tasks.json": COLUMNS}
    whole = desk.models.answers
    desk.models.answers = [whole[0], calls("final_result", pairs=[{"number": 0, "same": True}])]
    await desk.start({"tasks.json": listed})
    await desk.answer((await desk.cards())[0])
    assert await desk.titles() == ["Task number 0", "Renew the passport"]
    # What it lacked
    due = "SELECT count(*) FROM items WHERE due = '2027-03-04'"
    assert (await desk.importing.desk.run(due)).scalar_one() == 1


async def test_rules_go_to_the_page_on_how_to_work_with_you(desk: GoingThrough) -> None:
    desk.parts, desk.rules = {("rules.md",): "rules"}, ["Keep meetings short"]
    await desk.start({"rules.md": b"Keep meetings short"})
    await desk.answer((await desk.cards())[0])
    page = await desk.get("/api/agreement/working")
    assert "Keep meetings short" in str(page)


async def test_again_only_what_changed_is_grouped_and_what_you_changed_in_jess_is_shown(desk: GoingThrough) -> None:
    desk.parts, desk.tables = {("tasks.csv",): "tasks"}, {"tasks.csv": {"title": "title", "due": "due"}}
    first = b"id,title,due\n1,Paint the door,2027-01-04\n2,Call the bank,2027-01-05\n3,Sweep,\n"
    await desk.start({"tasks.csv": first})
    await desk.answer((await desk.cards())[0])
    run = desk.importing.desk.run
    bank = (await run("SELECT id FROM items WHERE title = 'Call the bank'")).scalar_one()
    changed = await desk.write("PATCH", f"/api/items/{bank}", {"title": "Call the bank at nine"})
    assert changed.is_success, changed.text
    later = b"id,title,due\n1,Paint the door,2027-02-04\n2,Call the bank,2027-02-05\n3,Sweep,\n4,New one,\n"
    await desk.start({"tasks.csv": later})
    (card,) = await desk.cards()
    part = await desk.part(card)
    assert part["pieces"] == 3
    found = {each["becomes"]["title"]: each for each in part["things"]}
    assert found["Call the bank"]["outcome"] == "skipped"
    assert found["Call the bank"]["there"]["title"] == "Call the bank at nine"
    await desk.answer(card)
    said = {each.title: each.due for each in await run("SELECT title, due::text FROM items")}
    assert said == {
        "Paint the door": "2027-02-04",
        "Call the bank at nine": "2027-01-05",
        "Sweep": None,
        "New one": None,
    }


async def test_what_was_left_out_can_be_taken_back_and_the_card_says_how_it_was_read(desk: GoingThrough) -> None:
    columns = COLUMNS | {"status": "state", "done": ["over"]}
    states = ["open", "over", "over"]
    listed = [{"id": str(at), "name": f"Row {at}", "when": "", "state": each} for at, each in enumerate(states)]
    desk.parts, desk.tables = {("tasks.json",): "tasks"}, {"tasks.json": columns}
    import_id = await desk.start({"tasks.json": json.dumps(listed).encode()})
    (card,) = await desk.cards()
    part = await desk.part(card)
    assert [each["outcome"] for each in part["things"]] == ["proposed", "left_out", "left_out"]
    read = {each["column"]: each["read_as"] for each in part["columns"]}
    assert read == {"name": "title", "when": "due", "state": "status"}
    back = await desk.write("PUT", f"/api/imports/things/{part['things'][1]['id']}/skipped", {"skipped": False})
    assert back.status_code == 200, back.text
    await desk.answer(card)
    assert (await desk.titles())[:2] == ["Row 0", "Row 1"]
    assert await desk.decided(import_id) == {"kept": 2, "left_out": 1}
