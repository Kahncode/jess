"""Items through the API: refusals that answer with what the app shows, labels, and undoing large changes."""

from typing import Any
from uuid import UUID

from httpx2 import AsyncClient

from jess.commands import Actor, Command, execute, undo
from jess.commands.items.lifecycle import Drop
from jess.commands.items.structure import MoveSpaceContents
from jess.db.database import Database
from tests.conftest import write_headers
from tests.items import big_project, space
from tests.test_commands import rows, snapshot


async def write(api: AsyncClient, method: str, url: str, body: dict[str, Any] | None = None) -> Any:  # noqa: ANN401
    response = await api.request(method, url, json=body, headers=write_headers())
    assert response.status_code == 200, response.text
    return response.json()["value"]


async def test_a_stale_body_save_changes_nothing_and_answers_both_versions(api: AsyncClient) -> None:
    work = await write(api, "POST", "/api/spaces", {"name": "Work"})
    task = await write(api, "POST", "/api/items", {"title": "Quotes", "space_id": work["id"], "body": "Two quotes."})
    base = task["body_revision_id"]
    await write(api, "PUT", f"/api/items/{task['id']}/body", {"body": "Jess's notes.", "base_revision_id": base})

    stale = {"body": "My notes.", "base_revision_id": base}
    refused = await api.put(f"/api/items/{task['id']}/body", json=stale, headers=write_headers())

    current = (await api.get(f"/api/items/{task['id']}")).json()
    assert refused.status_code == 409
    assert refused.json() | {"detail": ""} == {
        "error": "body_changed",
        "detail": "",
        "yours": "My notes.",
        "current": {"body": "Jess's notes.", "revision_id": current["body_revision_id"]},
    }
    assert current["body"] == "Jess's notes."


async def test_finishing_a_project_with_open_tasks_answers_their_number(api: AsyncClient) -> None:
    work = await write(api, "POST", "/api/spaces", {"name": "Work"})
    project = await write(api, "POST", "/api/items", {"title": "Workshop", "preset": "project", "space_id": work["id"]})
    for title in ("Outline", "Handouts"):
        await write(api, "POST", "/api/items", {"title": title, "parent_id": project["id"]})

    refused = await api.post(f"/api/items/{project['id']}/complete", json={}, headers=write_headers())

    assert (refused.status_code, refused.json()["error"], refused.json()["open"]) == (409, "open_items", 2)


async def test_a_label_name_is_one_label_whatever_its_case_and_merging_keeps_every_items_labels(
    api: AsyncClient,
) -> None:
    work = await write(api, "POST", "/api/spaces", {"name": "Work"})
    run, gym, walk = [
        await write(api, "POST", "/api/items", {"title": title, "space_id": work["id"]})
        for title in ("Run", "Gym", "Walk")
    ]
    health = await write(api, "POST", f"/api/items/{run['id']}/labels", {"name": "Health"})
    same = await write(api, "POST", f"/api/items/{gym['id']}/labels", {"name": " health "})
    fitness = await write(api, "POST", f"/api/items/{gym['id']}/labels", {"name": "Fitness"})
    await write(api, "POST", f"/api/items/{walk['id']}/labels", {"label_id": fitness["id"]})
    taken = await api.patch(f"/api/labels/{fitness['id']}", json={"name": "HEALTH"}, headers=write_headers())

    await write(api, "POST", f"/api/labels/{fitness['id']}/merge", {"into_label_id": health["id"]})

    assert same["id"] == health["id"]
    assert (taken.status_code, taken.json()["error"]) == (409, "label_name_taken")
    assert [(label["name"], label["items"]) for label in (await api.get("/api/labels")).json()] == [("Health", 3)]
    for task in (run, gym, walk):
        labels = (await api.get(f"/api/items/{task['id']}")).json()["labels"]
        assert [label["name"] for label in labels] == ["Health"]


async def test_dropping_a_large_project_and_moving_a_whole_space_are_undone_to_the_start(
    database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work, home = await space(session, "Work"), await space(session, "Home")
        project = await big_project(session, work, size=1000)
        start = rows(await snapshot(session))

        commands: list[Command[Any]] = [Drop(item_id=project), MoveSpaceContents(from_space_id=work, to_space_id=home)]
        for command in commands:
            done = await execute(session, command, actor=Actor.YOU)
            assert done.change_set_id is not None
            await undo(session, done.change_set_id, actor=Actor.YOU)
            assert rows(await snapshot(session)) == start
