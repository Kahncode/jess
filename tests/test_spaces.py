"""Spaces: a name is unique ignoring case, and a space is removed only once it is empty (features §4)."""

from httpx2 import AsyncClient

from tests.conftest import ScratchDatabase, write_headers


async def test_removing_a_space_that_is_not_empty_is_refused(
    api: AsyncClient, migrated_database: ScratchDatabase
) -> None:
    space_id = (await api.post("/api/spaces", json={"name": "Work"}, headers=write_headers())).json()["value"]["id"]
    # A table that holds a space's rows, as items will
    with migrated_database.owner_connection() as owner:
        owner.execute("CREATE TABLE things (id int PRIMARY KEY, space_id uuid NOT NULL REFERENCES spaces)")
        owner.execute("INSERT INTO things VALUES (1, %s)", (space_id,))

    refused = await api.delete(f"/api/spaces/{space_id}", headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "space_not_empty")
    assert [space["name"] for space in (await api.get("/api/spaces")).json()] == ["Work"]

    with migrated_database.owner_connection() as owner:
        owner.execute("DELETE FROM things")
    assert (await api.delete(f"/api/spaces/{space_id}", headers=write_headers())).status_code == 200
    assert (await api.get("/api/spaces")).json() == []


async def test_a_space_name_is_unique_ignoring_case(api: AsyncClient) -> None:
    await api.post("/api/spaces", json={"name": "Work"}, headers=write_headers())
    taken = await api.post("/api/spaces", json={"name": " work "}, headers=write_headers())
    assert (taken.status_code, taken.json()["error"]) == (409, "space_name_taken")
