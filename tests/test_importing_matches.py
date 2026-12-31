"""What an import does to the tasks there are (features §4b): it adds what they lack, and never merges on a guess."""

import json
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.layer import Actor, execute
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_openrouter import calls
from tests.importing_desk import Always, GoingThrough, going_through

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")

COLUMNS = {
    "title": "name",
    "notes": ["text"],
    "due": "when",
    "repeats": "every",
    "labels": "tags",
    "project": "list",
    "steps": "steps",
    "status": "state",
    "paused": ["later"],
}
FACETS = (
    "SELECT items.title, items.body, items.status, items.due::text, above.title AS project, series.rule,"
    " (SELECT string_agg(name, ',' ORDER BY name) FROM item_labels JOIN labels ON labels.id = label_id"
    " WHERE item_id = items.id) AS labels,"
    " (SELECT string_agg(title, ',' ORDER BY id) FROM items steps WHERE steps.parent_id = items.id) AS steps"
    " FROM items LEFT JOIN items above ON above.id = items.parent_id"
    " LEFT JOIN series ON series.item_id = items.id AND stopped_at IS NULL WHERE items.title = :title"
)


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoingThrough]:
    async with going_through(settings, database, user_id, tmp_path, monkeypatch) as going:
        async with database.transaction(user_id=user_id) as session:
            await execute(session, ChangeSettings(home_time_zone="Europe/Brussels"), actor=Actor.YOU)
        going.parts, going.tables = {("t.json",): "tasks"}, {"t.json": COLUMNS}
        yield going


async def add(desk: GoingThrough, title: str, **given: Any) -> str:  # noqa: ANN401 - of the item
    where = {} if "parent_id" in given else {"space_id": desk.importing.desk.space}
    made = await desk.write("POST", "/api/items", {"title": title} | where | given)
    assert made.is_success, made.text
    return made.json()["value"]["id"]


def listed(*tasks: dict[str, Any]) -> dict[str, bytes]:
    # Every column in each, as the names are checked
    every = dict.fromkeys(["name", "text", "when", "every", "tags", "list", "steps", "state"], "")
    return {"t.json": json.dumps([every | each for each in tasks]).encode()}


@pytest.mark.parametrize("same", [None, False])
async def test_a_task_said_to_be_another_is_added_in_its_own_project(desk: GoingThrough, same: bool | None) -> None:  # noqa: FBT001 - a case
    client = await add(desk, "Client A", preset="project")
    await add(desk, "Send the invoice", parent_id=client)
    desk.models.answers = [desk.models.answers[0], calls("final_result", pairs=[{"number": 0, "same": same}])]
    await desk.start(listed({"name": "Send the invoice", "list": "Client B"}))
    (card,) = await desk.cards()
    for question in (await desk.part(card))["questions"]:
        await desk.write("POST", f"/api/imports/questions/{question['id']}/answer", {"option": 1})
    await desk.answer(card)
    assert await desk.titles() == ["Client A", "Send the invoice", "Client B", "Send the invoice"]


async def test_past_the_questions_a_card_holds_nothing_is_merged_on_a_guess(desk: GoingThrough) -> None:
    for number in range(11):
        await add(desk, f"Renew the passport {number}{number}")
    desk.models.answers = [
        desk.models.answers[0],
        calls("final_result", pairs=[{"number": number, "same": None} for number in range(11)]),
    ]
    await desk.start(listed(*({"name": f"Renew passport {number}{number}"} for number in range(11))))
    (card,) = await desk.cards()
    part = await desk.part(card)
    assert len(part["questions"]) == 10
    assert [each["becomes"]["same_as"] is None for each in part["things"]] == [False] * 10 + [True]
    assert "Renew the passport" in part["things"][10]["why"]


async def test_a_task_you_have_gets_what_it_lacks_and_keeps_the_rest(desk: GoingThrough) -> None:
    await add(desk, "Water plants", body="Mine")
    row = {"text": "Theirs", "every": "FREQ=WEEKLY", "when": "2027-03-04", "tags": "home", "list": "House"}
    await desk.start(listed({"name": "Water plants", "steps": "Fill the can", "state": "later"} | row))
    await desk.answer((await desk.cards())[0])
    (item,) = await desk.importing.desk.run(FACETS, title="Water plants")
    assert tuple(item)[1:] == ("Mine", "not_started", None, "House", "FREQ=WEEKLY", "home", "Fill the can")


async def test_what_changed_at_the_source_changes_all_of_its_task(desk: GoingThrough) -> None:
    row = {"id": "1", "name": "Water plants", "every": "FREQ=WEEKLY", "tags": "home", "list": "House"}
    other = {"id": "2", "name": "Sweep", "state": "later"}
    whole = desk.models.answers
    for some in (
        [row, other],
        [
            row | {"every": "FREQ=DAILY", "tags": "green", "list": "Garden", "steps": "Fill the can", "state": "later"},
            other | {"state": "", "when": "2027-03-04"},
        ],
    ):
        desk.models.answers = Always(whole[0])
        await desk.start(listed(*some))
        await desk.answer((await desk.cards())[0])
    (item,) = await desk.importing.desk.run(FACETS, title="Water plants")
    assert tuple(item)[2:] == ("paused", None, "Garden", "FREQ=DAILY", "green,home", "Fill the can")
    (item,) = await desk.importing.desk.run(FACETS, title="Sweep")
    assert (item.status, item.due) == ("not_started", "2027-03-04")


async def test_a_step_that_changed_alone_changes_the_step_not_its_task(desk: GoingThrough) -> None:
    desk.tables = {"t.csv": {"title": "name", "step_of": "of"}}
    desk.parts = {("t.csv",): "tasks"}
    for step in ("Fill the can", "Fill both cans"):
        await desk.start({"t.csv": f"id,name,of\n1,Water plants,\n2,{step},1\n".encode()})
        await desk.answer((await desk.cards())[0])
    assert await desk.titles() == ["Water plants", "Fill both cans"]
