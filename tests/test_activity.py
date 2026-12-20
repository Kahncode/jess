"""Activity: change sets newest first, filtered, searched and paged, each saying whether it can be undone."""

from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient

from jess.commands import Actor, execute
from jess.commands.layer import record_failure
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from tests.conftest import write_headers


async def post(api: AsyncClient, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    response = await api.post(url, json=body, headers=write_headers())
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
async def spaces(api: AsyncClient, database: Database, user_id: UUID) -> dict[str, str]:
    """Work, renamed Office; Home, with a failure of Jess's in it; and a settings change by Jess."""
    work = (await post(api, "/api/spaces", {"name": "Work"}))["value"]["id"]
    home = (await post(api, "/api/spaces", {"name": "Home"}))["value"]["id"]
    response = await api.patch(f"/api/spaces/{work}", json={"name": "Office"}, headers=write_headers())
    assert response.status_code == 200
    async with database.transaction(user_id=user_id) as session:
        await record_failure(
            session, actor=Actor.JESS, summary="Couldn't read the calendar", failure="Signed out", space_id=UUID(home)
        )
        await execute(session, ChangeSettings(theme_enabled=True), actor=Actor.JESS)
    return {"work": work, "home": home}


async def summaries(api: AsyncClient, **params: str | list[str]) -> list[str]:
    response = await api.get("/api/activity", params=params)
    assert response.status_code == 200, response.text
    return [entry["summary"] for entry in response.json()["entries"]]


async def test_activity_filters_and_searches(api: AsyncClient, spaces: dict[str, str]) -> None:
    assert await summaries(api) == [
        "Changed settings: theme",
        "Couldn't read the calendar",
        'Renamed the space "Work" to "Office"',
        'Added the space "Home"',
        'Added the space "Work"',
    ]
    assert await summaries(api, actor="jess") == ["Changed settings: theme", "Couldn't read the calendar"]
    assert await summaries(api, actor=["jess", "system"]) == await summaries(api, actor="jess")
    assert await summaries(api, space_id=spaces["home"]) == ["Couldn't read the calendar", 'Added the space "Home"']
    assert await summaries(api, failed="true") == ["Couldn't read the calendar"]
    assert await summaries(api, q="OFFICE") == ['Renamed the space "Work" to "Office"']
    assert await summaries(api, q="%") == []


@pytest.mark.usefixtures("spaces")
async def test_activity_pages_newest_first(api: AsyncClient) -> None:
    everything = (await api.get("/api/activity")).json()["entries"]
    paged, before = [], None
    while True:
        params = {"limit": "2"} | ({"before": before} if before else {})
        page = (await api.get("/api/activity", params=params)).json()
        paged += page["entries"]
        if (before := page["next_before"]) is None:
            break
    assert [entry["id"] for entry in paged] == [entry["id"] for entry in everything]
    assert len(everything) == 5


async def undo_states(api: AsyncClient) -> dict[str, tuple[str, list]]:
    entries = (await api.get("/api/activity")).json()["entries"]
    return {entry["summary"]: (entry["undo"], entry["changed_since"]) for entry in entries}


async def test_activity_shows_what_changed_since_and_undoes(api: AsyncClient, spaces: dict[str, str]) -> None:
    states = await undo_states(api)
    changed = [{"table": "spaces", "row_id": spaces["work"], "state": "changed", "columns": ["name"]}]
    assert states['Added the space "Work"'] == ("changed_since", changed)
    assert states['Renamed the space "Work" to "Office"'] == ("available", [])
    assert states["Couldn't read the calendar"] == ("not_undoable", [])
    entries = (await api.get("/api/activity")).json()["entries"]
    # What an entry touched is named as it is now
    assert [c["name"] for e in entries if e["summary"] == 'Added the space "Work"' for c in e["changes"]] == ["Office"]

    rename = next(e for e in (await api.get("/api/activity")).json()["entries"] if e["summary"].startswith("Renamed"))
    await post(api, f"/api/activity/{rename['id']}/undo")

    states = await undo_states(api)
    assert states['Renamed the space "Work" to "Office"'] == ("undone", [])
    assert states['Undid: Renamed the space "Work" to "Office"'] == ("not_undoable", [])
    assert states['Added the space "Work"'] == ("available", [])
