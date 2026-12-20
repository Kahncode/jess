"""Every write carries an idempotency key: a repeat applies once and gets the first answer, also sent at once."""

import asyncio
from uuid import UUID

from httpx2 import AsyncClient

from jess.commands.spaces import list_spaces
from jess.db.database import Database
from tests.conftest import ScratchDatabase, write_headers


async def space_names(database: Database, user_id: UUID) -> list[str]:
    async with database.transaction(user_id=user_id) as session:
        return [space.name for space in await list_spaces(session)]


async def test_a_repeat_applies_once_and_gets_the_first_answer(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    headers = write_headers("create work")
    first = await api.post("/api/spaces", json={"name": "Work"}, headers=headers)
    again = await api.post("/api/spaces", json={"name": "Work"}, headers=headers)

    assert first.status_code == again.status_code == 200
    assert again.content == first.content
    assert await space_names(database, user_id) == ["Work"]


async def test_two_sent_at_once_apply_once(api: AsyncClient, database: Database, user_id: UUID) -> None:
    headers = write_headers("create work")
    first, second = await asyncio.gather(
        api.post("/api/spaces", json={"name": "Work"}, headers=headers),
        api.post("/api/spaces", json={"name": "Work"}, headers=headers),
    )

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.content == second.content
    assert await space_names(database, user_id) == ["Work"]


async def test_the_same_key_with_another_request_is_refused(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    headers = write_headers("create a space")
    await api.post("/api/spaces", json={"name": "Work"}, headers=headers)
    other = await api.post("/api/spaces", json={"name": "Home"}, headers=headers)

    assert (other.status_code, other.json()["error"]) == (422, "idempotency_key_reused")
    assert await space_names(database, user_id) == ["Work"]


async def test_a_key_is_kept_for_30_days(
    api: AsyncClient, database: Database, user_id: UUID, migrated_database: ScratchDatabase
) -> None:
    headers = write_headers("create a space")
    await api.post("/api/spaces", json={"name": "Work"}, headers=headers)
    with migrated_database.owner_connection() as owner:
        owner.execute("UPDATE idempotency_keys SET created_at = now() - interval '30 days 1 second'")

    reused = await api.post("/api/spaces", json={"name": "Home"}, headers=headers)

    assert reused.status_code == 200
    assert await space_names(database, user_id) == ["Work", "Home"]


async def test_a_refused_write_keeps_no_key(api: AsyncClient, database: Database, user_id: UUID) -> None:
    await api.post("/api/spaces", json={"name": "Work"}, headers=write_headers())
    headers = write_headers("rename")
    space_id = (await api.get("/api/spaces")).json()[0]["id"]
    await api.post("/api/spaces", json={"name": "Home"}, headers=write_headers())

    taken = await api.patch(f"/api/spaces/{space_id}", json={"name": "home"}, headers=headers)
    await api.delete(f"/api/spaces/{(await api.get('/api/spaces')).json()[1]['id']}", headers=write_headers())
    retried = await api.patch(f"/api/spaces/{space_id}", json={"name": "home"}, headers=headers)

    assert (taken.status_code, retried.status_code) == (409, 200)
    assert await space_names(database, user_id) == ["home"]
