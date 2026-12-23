"""
Spaces: a name is unique ignoring case, and a space is removed only once it is empty, never the last (features §4).
"""

from typing import Any

from httpx2 import AsyncClient

from tests.conftest import ScratchDatabase, write_headers


async def write(api: AsyncClient, method: str, url: str, body: dict[str, Any] | None = None) -> Any:  # noqa: ANN401
    response = await api.request(method, url, json=body, headers=write_headers())
    assert response.status_code == 200, response.text
    return response.json()


async def test_removing_a_space_that_is_not_empty_is_refused(
    api: AsyncClient, migrated_database: ScratchDatabase
) -> None:
    space_id = (await write(api, "POST", "/api/spaces", {"name": "Work"}))["value"]["id"]
    await write(api, "POST", "/api/spaces", {"name": "Personal"})
    # A table that holds a space's rows, as items will
    with migrated_database.owner_connection() as owner:
        owner.execute("CREATE TABLE things (id int PRIMARY KEY, space_id uuid NOT NULL REFERENCES spaces)")
        owner.execute("INSERT INTO things VALUES (1, %s)", (space_id,))

    refused = await api.delete(f"/api/spaces/{space_id}", headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "space_not_empty")
    assert [space["name"] for space in (await api.get("/api/spaces")).json()] == ["Work", "Personal"]

    with migrated_database.owner_connection() as owner:
        owner.execute("DELETE FROM things")
    assert (await api.delete(f"/api/spaces/{space_id}", headers=write_headers())).status_code == 200
    assert [space["name"] for space in (await api.get("/api/spaces")).json()] == ["Personal"]


async def test_the_only_space_left_stays(api: AsyncClient) -> None:
    space_id = (await write(api, "POST", "/api/spaces", {"name": "Work"}))["value"]["id"]
    refused = await api.delete(f"/api/spaces/{space_id}", headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "last_space")


async def test_removing_a_space_moves_everything_in_it_and_one_undo_brings_it_all_back(api: AsyncClient) -> None:
    work = (await write(api, "POST", "/api/spaces", {"name": "Work"}))["value"]
    personal = (await write(api, "POST", "/api/spaces", {"name": "Personal"}))["value"]
    project = await write(api, "POST", "/api/items", {"title": "Clients", "preset": "project", "space_id": work["id"]})
    ids = [project["value"]["id"]]
    for title in ("Invoice", "Call", "Old idea"):
        created = await write(api, "POST", "/api/items", {"title": title, "parent_id": ids[0]})
        ids.append(created["value"]["id"])
    await write(api, "POST", f"/api/items/{ids[1]}/complete", {})
    await write(api, "POST", f"/api/items/{ids[3]}/drop", {})
    listed = {space["name"]: space["holds"] for space in (await api.get("/api/spaces")).json()}
    assert listed["Work"] == {"tasks": 3, "projects": 1, "goals": 0, "objectives": 0, "follow_ups": 0}

    removed = await write(api, "DELETE", f"/api/spaces/{work['id']}?move_to={personal['id']}")

    async def spaces_of_items() -> set[str]:
        return {(await api.get(f"/api/items/{item_id}")).json()["space_id"] for item_id in ids}

    assert [space["name"] for space in (await api.get("/api/spaces")).json()] == ["Personal"]
    assert await spaces_of_items() == {personal["id"]}

    await write(api, "POST", f"/api/activity/{removed['change_set_id']}/undo")
    assert [space["name"] for space in (await api.get("/api/spaces")).json()] == ["Work", "Personal"]
    assert await spaces_of_items() == {work["id"]}


async def test_a_space_name_is_unique_ignoring_case(api: AsyncClient) -> None:
    await api.post("/api/spaces", json={"name": "Work"}, headers=write_headers())
    taken = await api.post("/api/spaces", json={"name": " work "}, headers=write_headers())
    assert (taken.status_code, taken.json()["error"]) == (409, "space_name_taken")
