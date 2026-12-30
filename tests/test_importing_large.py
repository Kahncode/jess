"""An import whose parts come to more than one card, one answer or one list of tables holds (tech §4.8)."""

import json
import re
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_openrouter import Reply, calls
from tests.importing_desk import GROUPS, MARKS, Always, GoingThrough, going_through, rows, task

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoingThrough]:
    async with going_through(settings, database, user_id, tmp_path, monkeypatch) as going:
        yield going


async def test_a_part_that_comes_to_more_than_a_card_holds_is_on_several(desk: GoingThrough) -> None:
    many = {"a.md": 60, "b.md": 60, "c.md": 130}
    desk.parts = {tuple(many): "tasks"}
    desk.read = lambda number, path: [task(number, f"{path} {at}") for at in range(many[path])]
    pause = {"label": "Pause them", "changes": [{"tasks": [61, 249], "someday": True}]}
    desk.questions = [{"title": "Still going?", "options": [{"label": "Yes"}, pause]}]
    import_id = await desk.start(dict.fromkeys(many, b"A list"))
    shown = await desk.get(f"/api/imports/{import_id}/parts")
    assert [(each["state"], each["pieces"]) for each in shown] == [("asked", 1)] * 3 + [("prepared", 1)]
    details = [await desk.get(f"/api/imports/parts/{each['id']}") for each in shown]
    assert [len(each["things"]) for each in details] == [60, 60, 100, 30]
    assert details[3]["things"][0]["paths"] == ["c.md"]
    # The question is on the cards it changes, about the same tasks
    assert [len(each["questions"]) for each in details] == [0, 1, 0, 1]
    for _ in range(3):
        card = (await desk.cards())[0]
        for question in (await desk.part(card))["questions"]:
            await desk.write("POST", f"/api/imports/questions/{question['id']}/answer", {"option": 1})
        await desk.answer(card, yes=not card["payload"]["title"].endswith('(3 of 4)"?'))
    # The last file isn't decided before the last of its cards
    assert await desk.decided(import_id) == {"kept": 2, None: 1}
    (card,) = await desk.cards()
    (question,) = (await desk.part(card))["questions"]
    await desk.write("POST", f"/api/imports/questions/{question['id']}/answer", {"option": 1})
    await desk.answer(card)
    assert await desk.decided(import_id) == {"kept": 3}
    assert len(await desk.titles()) == 150
    paused = "SELECT title FROM items WHERE status = 'paused' ORDER BY title"
    assert (await desk.importing.desk.run(paused)).scalars().all() == ["b.md 1", "c.md 129"]


async def test_a_file_with_more_than_one_answer_holds_is_read_in_halves(desk: GoingThrough) -> None:
    desk.parts = {("list.md",): "tasks"}
    whole = desk.models.answers[0]

    def answer(told: str) -> Reply:
        if GROUPS in told:
            return whole(told)
        found = re.findall(r"^Water plant \d+$", MARKS.sub("", told), re.MULTILINE)
        return calls("final_result", tasks=[task(0, each) for each in found])

    desk.models.answers = Always(answer)
    lines = [f"Water plant {number}" for number in range(600)]
    import_id = await desk.start({"list.md": "\n".join(lines).encode()})
    shown = await desk.get(f"/api/imports/{import_id}/parts")
    things = [each for part in shown for each in (await desk.get(f"/api/imports/parts/{part['id']}"))["things"]]
    assert [each["becomes"]["title"] for each in things] == lines


async def test_41_tables_are_told_what_their_columns_mean(desk: GoingThrough) -> None:
    desk.parts, desk.tables = {("lists/",): "tasks"}, {"lists/": {"title": "title"}}
    # The last ones have columns of their own, past those shown with what they hold
    files = {f"lists/{at:02}.csv": f"title,note{at}\nTask {at},x\n".encode() for at in range(41)}
    import_id = await desk.start(files)
    assert len(await desk.get(f"/api/imports/{import_id}/parts")) == 41
    assert "note40" in desk.grouped[0]


async def test_a_step_far_from_its_task_stays_with_it(desk: GoingThrough) -> None:
    listed = [*json.loads(rows(100)), {"id": "s", "name": "First step", "when": "", "of": "0"}]
    desk.parts, desk.tables = {("t.json",): "tasks"}, {"t.json": {"title": "name", "step_of": "of"}}
    await desk.start({"t.json": json.dumps(listed).encode()})
    while cards := await desk.cards():
        await desk.answer(cards[0])
    query = "SELECT above.title FROM items JOIN items above ON above.id = items.parent_id"
    assert (await desk.importing.desk.run(query)).scalars().all() == ["Task number 0"]
    assert len(await desk.titles()) == 101
