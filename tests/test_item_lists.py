"""Lists of items: each filter, sorting, progress, and a page of 2,000 items in a fixed number of queries."""

from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import event

from jess.commands.items.common import Owner, Preset
from jess.commands.items.filters import ItemFilter
from jess.commands.items.labels import LabelItem
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.lists import list_items
from jess.db.database import Database
from tests.conftest import write_headers
from tests.items import big_project, item, run, space

type Ids = dict[str, UUID]


@pytest.fixture
async def ids(database: Database, user_id: UUID) -> Ids:
    """Work: a workshop with tasks. Home: a goal served by a task and a project, two labeled tasks, a dropped idea."""
    async with database.transaction(user_id=user_id) as session:
        found: Ids = {"work": await space(session, "Work"), "home": await space(session, "Home")}

        async def add(title: str, **fields: Any) -> UUID:  # noqa: ANN401
            found[title] = (await item(session, title, **fields)).id
            return found[title]

        workshop = await add("Workshop", preset=Preset.PROJECT, space_id=found["work"])
        await add("Outline", parent_id=workshop, due=date(2027, 1, 10), owner=Owner.JESS)
        await add("Print", parent_id=await add("Handouts", parent_id=workshop, due=date(2027, 2, 10)))
        fit = await add("Fit", preset=Preset.GOAL, space_id=found["home"])
        for title in ("Gym", "Training"):
            await run(
                session,
                Link(kind=LinkKind.SERVES, from_item_id=await add(title, space_id=found["home"]), to_item_id=fit),
            )
        await add("Intervals", parent_id=found["Training"])
        await run(session, Complete(item_id=await add("Run", space_id=found["home"])))
        for title in ("Run", "Gym"):
            found["health"] = (await run(session, LabelItem(item_id=found[title], name="Health"))).id
        await run(session, Drop(item_id=await add("Old idea", space_id=found["home"])))
    return found


FILTERS: list[tuple[str, Callable[[Ids], dict[str, Any]], list[str]]] = [
    ("none", lambda _: {}, ["Workshop", "Outline", "Handouts", "Print", "Fit", "Gym", "Training", "Intervals", "Run"]),
    ("space", lambda i: {"space_id": i["work"]}, ["Workshop", "Outline", "Handouts", "Print"]),
    ("project", lambda i: {"project_id": i["Workshop"]}, ["Outline", "Handouts", "Print"]),
    ("label", lambda i: {"label_id": i["health"]}, ["Gym", "Run"]),
    ("owner", lambda _: {"owner": "jess"}, ["Outline"]),
    ("status", lambda _: {"status": ["done", "dropped"]}, ["Run", "Old idea"]),
    ("due before", lambda _: {"due_before": "2027-01-31"}, ["Outline"]),
    ("due after", lambda _: {"due_after": "2027-02-01"}, ["Handouts"]),
    ("goal", lambda i: {"goal_id": i["Fit"]}, ["Gym", "Training", "Intervals"]),
    (
        "sorted by due date",
        lambda i: {"space_id": i["work"], "sort": "due"},
        ["Outline", "Handouts", "Workshop", "Print"],
    ),
    ("sorted by title", lambda i: {"project_id": i["Workshop"], "sort": "title"}, ["Handouts", "Outline", "Print"]),
]


@pytest.mark.parametrize(("params", "titles"), [(p, t) for _, p, t in FILTERS], ids=[name for name, *_ in FILTERS])
async def test_each_filter(
    api: AsyncClient, ids: Ids, params: Callable[[Ids], dict[str, Any]], titles: list[str]
) -> None:
    response = await api.get("/api/items", params=params(ids))
    assert response.status_code == 200, response.text
    assert [entry["title"] for entry in response.json()["items"]] == titles


async def test_pages_follow_each_other(api: AsyncClient, ids: Ids) -> None:
    first = (await api.get("/api/items", params={"space_id": str(ids["work"]), "limit": 3})).json()
    second = (await api.get("/api/items", params={"space_id": str(ids["work"]), "offset": first["next_offset"]})).json()
    assert [e["title"] for e in first["items"] + second["items"]] == ["Workshop", "Outline", "Handouts", "Print"]
    assert second["next_offset"] is None


async def test_a_project_shows_its_progress_from_its_known_work(api: AsyncClient, ids: Ids) -> None:
    completed = await api.post(f"/api/items/{ids['Outline']}/complete", json={}, headers=write_headers())
    assert completed.status_code == 200, completed.text
    workshop = (await api.get(f"/api/items/{ids['Workshop']}")).json()
    # Its known work is what has nothing under it: the outline, and the printing under the handouts
    assert {k: workshop["progress"][k] for k in ("done", "total", "open")} == {"done": 1, "total": 2, "open": 2}
    assert [child["title"] for child in workshop["children"]] == ["Outline", "Handouts"]


async def test_a_waiting_item_comes_with_its_open_wait(api: AsyncClient, ids: Ids) -> None:
    wait = {"who": "Mr. Brandt", "what": "The cellar key", "chase_on": "2027-01-08"}
    waiting = await api.post(f"/api/items/{ids['Outline']}/wait", json=wait, headers=write_headers())
    assert waiting.status_code == 200, waiting.text
    listed = (await api.get("/api/items", params={"project_id": str(ids["Workshop"])})).json()["items"]
    assert {entry["title"]: entry["wait"] for entry in listed} == {"Outline": wait, "Handouts": None, "Print": None}


async def test_a_list_of_2000_items_takes_nine_queries(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        project = await big_project(session, await space(session, "Work"), size=2000)
        await run(session, LabelItem(item_id=project, name="Big"))
        statements: list[str] = []

        def count(*args: Any) -> None:  # noqa: ANN401
            statements.append(args[2])

        event.listen(database.engine.sync_engine, "before_cursor_execute", count)
        page = await list_items(session, ItemFilter(), limit=2000)
        event.remove(database.engine.sync_engine, "before_cursor_execute", count)

    assert (len(page.items), page.next_offset) == (2000, 2000)
    assert page.items[0].labels[0].name == "Big"
    assert page.items[0].progress is not None
    step = page.items[0].next_step
    assert step is not None
    assert step.step is not None
    assert step.step.title == "Part 1 task 1"
    assert len(statements) == 9
