"""
The onboarding (features §4b): "What to help with" adds nothing twice, and new steps come as cards.

A step a release adds after you finished arrives as one card, raised once; skipped, it stays skipped.
"""

import asyncio
from typing import Any

import psycopg
import pytest
from httpx2 import AsyncClient

from tests.conftest import ScratchDatabase, write_headers
from tests.databases import migrate


async def write(api: AsyncClient, method: str, url: str, body: dict[str, Any]) -> Any:  # noqa: ANN401
    response = await api.request(method, url, json=body, headers=write_headers())
    assert response.status_code == 200, response.text
    return response.json()


async def names(api: AsyncClient, what: str) -> list[str]:
    return sorted(entry["name"] for entry in (await api.get(f"/api/{what}")).json())


async def test_going_through_what_to_help_with_again_adds_nothing_twice_and_keeps_what_you_left(
    api: AsyncClient,
) -> None:
    chosen = {"spaces": ["Work", "Personal"], "labels": ["Home", "Health"]}
    await write(api, "PUT", "/api/onboarding/help", chosen)
    await write(api, "POST", "/api/labels", {"name": "Garden"})

    # The same choice, another case, and the label added since among them: nothing changes
    again = {"spaces": ["work", "Personal"], "labels": ["Home", "health", "Garden"]}
    assert (await write(api, "PUT", "/api/onboarding/help", again))["change_set_id"] is None

    changed = await write(api, "PUT", "/api/onboarding/help", {"spaces": ["Personal"], "labels": ["Home", "Money"]})
    assert (await names(api, "spaces"), await names(api, "labels")) == (["Personal"], ["Home", "Money"])

    # One undo brings back the whole choice as it was
    await write(api, "POST", f"/api/activity/{changed['change_set_id']}/undo", {})
    assert await names(api, "spaces") == ["Personal", "Work"]
    assert await names(api, "labels") == ["Garden", "Health", "Home"]


async def test_a_space_that_holds_something_is_never_removed_by_the_choice(api: AsyncClient) -> None:
    await write(api, "PUT", "/api/onboarding/help", {"spaces": ["Work", "Personal"], "labels": []})
    work = next(space for space in (await api.get("/api/spaces")).json() if space["name"] == "Work")
    await write(api, "POST", "/api/items", {"title": "Invoice", "space_id": work["id"]})

    refused = await api.put(
        "/api/onboarding/help", json={"spaces": ["Personal"], "labels": ["Home"]}, headers=write_headers()
    )
    assert (refused.status_code, refused.json()["error"]) == (409, "space_not_empty")
    assert (await names(api, "spaces"), await names(api, "labels")) == (["Personal", "Work"], [])


NEW_STEP = {"key": "backups", "title": "Back up everything?", "line": "A copy of everything, in storage you own."}


async def new_cards(api: AsyncClient) -> list[dict[str, Any]]:
    inbox = (await api.get("/api/decisions")).json()
    return [card for group in inbox.values() for card in group if card["kind"] == "onboarding.new"]


async def test_a_step_added_before_you_finished_raises_no_card(api: AsyncClient) -> None:
    raised = await write(api, "POST", "/api/onboarding/news", {"news": [NEW_STEP]})
    assert (raised["value"], await new_cards(api)) == (0, [])


async def test_a_step_added_after_you_finished_raises_one_card_once_and_skipping_it_keeps_it_skipped(
    api: AsyncClient,
) -> None:
    await write(api, "POST", "/api/onboarding/finish", {"keys": ["sign-in", "you", "help"]})
    # The steps there when you finished never come as cards; the new one does, once
    news = {"news": [{"key": "you", "title": "What should I call you?"}, NEW_STEP]}
    assert (await write(api, "POST", "/api/onboarding/news", news))["value"] == 1
    assert (await write(api, "POST", "/api/onboarding/news", news))["value"] == 0
    [card] = await new_cards(api)
    assert (card["matter_key"], card["decide_by"], card["payload"]["title"]) == (
        "onboarding:backups",
        None,
        "Back up everything?",
    )

    answer = {"version": card["version"], "answer": {"template": "choose", "option": "skip"}}
    await write(api, "POST", f"/api/decisions/{card['id']}/answer", answer)

    assert (await write(api, "POST", "/api/onboarding/news", news))["value"] == 0
    assert await new_cards(api) == []
    assert (await api.get("/api/onboarding")).json()["marks"]["backups"] == "skipped"


async def test_a_step_you_confirmed_after_skipping_it_is_marked_so_and_stays_once_you_finish(api: AsyncClient) -> None:
    await write(api, "POST", "/api/onboarding/skip", {"key": "windows"})
    await write(api, "POST", "/api/onboarding/confirm", {"key": "windows"})
    await write(api, "POST", "/api/onboarding/finish", {"keys": ["windows"]})

    assert (await api.get("/api/onboarding")).json()["marks"] == {"windows": "confirmed"}


async def test_a_confirmed_step_is_met_once_its_migration_is_rolled_back(
    api: AsyncClient, migrated_database: ScratchDatabase
) -> None:
    await write(api, "POST", "/api/onboarding/confirm", {"key": "windows"})

    await asyncio.to_thread(migrate, migrated_database.owner_url, "0036", down=True)

    with migrated_database.owner_connection() as connection:
        assert connection.execute("SELECT key, state FROM onboarding_marks").fetchall() == [("windows", "met")]
        # Writes outside a command are refused again
        with pytest.raises(psycopg.DatabaseError, match="outside the command layer"):
            connection.execute("UPDATE onboarding_marks SET state = 'skipped'")
