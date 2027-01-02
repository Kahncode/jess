"""Keys for your other agents (features §18b, tech §1.20): what each opens, by the API, and what comes of what it writes."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx2 import AsyncClient
from sqlalchemy import select, text

from jess.api.agent_limit import AgentLimit
from jess.api.main import create_app
from jess.commands.injection.origins import outside_items
from jess.commands.items.links import Link, LinkKind
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.models import Decision
from jess.settings import JessSettings
from tests.agent_keys_desk import as_agent, make_key, once
from tests.conftest import write_headers
from tests.items import item, run, space


@pytest.fixture
async def app(settings: JessSettings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    yield app
    await app.state.database.close()


@pytest.fixture
async def spaces(database: Database, user_id: UUID) -> tuple[UUID, UUID]:
    async with database.transaction(user_id=user_id) as session:
        return await space(session, "Work"), await space(session, "Personal")


async def _open_card(database: Database, user_id: UUID) -> Decision | None:
    async with database.transaction(user_id=user_id) as session:
        query = select(Decision).where(Decision.kind == "agents.added", Decision.state == "open")
        return (await session.execute(query)).scalar_one_or_none()


async def _answer(api: AsyncClient, card: Decision, **answer: Any) -> None:  # noqa: ANN401
    body = {"version": card.version, "answer": {"template": "confirm"} | answer}
    done = await api.post(f"/api/decisions/{card.id}/answer", json=body, headers=write_headers())
    assert done.status_code == 200, done.text


async def test_a_key_sees_nothing_of_another_space(
    app: FastAPI, api: AsyncClient, database: Database, user_id: UUID, spaces: tuple[UUID, UUID]
) -> None:
    """Not by its id, a search, a project or a link; nor can it write there."""
    work, personal = spaces
    async with database.transaction(user_id=user_id) as session:
        mine = await item(session, "Zanzibar report", space_id=work)
        hidden = await item(session, "Zanzibar holiday", space_id=personal, body="Zanzibar")
        await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=hidden.id, to_item_id=mine.id))
    made = await make_key(api, work)

    async with as_agent(app, made["secret"]) as agent:
        path = f"/api/agent/items/{hidden.id}"
        refused = [
            await agent.get(path),
            await agent.patch(path, json={"title": "Mine"}, headers=once()),
            await agent.post(f"{path}/done", headers=once()),
            await agent.put(f"{path}/working", json={}, headers=once()),
            await agent.post("/api/agent/items", json={"title": "In", "parent_id": str(hidden.id)}, headers=once()),
            await agent.post("/api/agent/items", json={"title": "In", "space": "Personal"}, headers=once()),
            await agent.post(
                "/api/agent/items", json={"title": "In", "space": "Work", "after": [str(hidden.id)]}, headers=once()
            ),
        ]
        found = (await agent.get("/api/agent/items", params={"text": "zanzibar"})).json()
        under = (await agent.get("/api/agent/items", params={"project_id": str(hidden.id)})).json()
        read = await agent.get(f"/api/agent/items/{mine.id}")

    assert [each.status_code for each in refused] == [404] * 7
    assert [each["title"] for each in found["items"]] == ["Zanzibar report"]
    assert under["items"] == []
    assert read.json()["after"] == []
    assert str(hidden.id) not in read.text
    assert await _open_card(database, user_id) is None


async def test_a_key_removed_replaced_or_ended_is_refused_at_the_next_request(
    app: FastAPI, api: AsyncClient, spaces: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    key = await make_key(api, spaces[0])
    path = f"/api/agents/{key['key']['id']}"

    async def status(secret: str) -> int:
        async with as_agent(app, secret) as agent:
            return (await agent.get("/api/agent")).status_code

    assert await status(key["secret"]) == 200
    again = (await api.post(f"{path}/replace", headers=write_headers())).json()["value"]
    assert (await status(key["secret"]), await status(again["secret"])) == (401, 200)
    assert (await api.delete(path, headers=write_headers())).status_code == 200
    assert (await status(again["secret"]), (await api.get("/api/agents")).json()) == (401, [])

    # Made three days ago, for that day alone
    before = datetime.now(UTC) - timedelta(days=3)
    monkeypatch.setattr(clock, "now", lambda: before)
    ended = await make_key(api, spaces[0], ends_on=before.date().isoformat())
    assert await status(ended["secret"]) == 401


async def test_the_secret_is_shown_once_and_only_its_hash_is_kept(
    api: AsyncClient, database: Database, spaces: tuple[UUID, UUID]
) -> None:
    body, headers = {"name": "Codex", "space_ids": [str(spaces[0])]}, write_headers()
    made = await api.post("/api/agents", json=body, headers=headers)
    again = await api.post("/api/agents", json=body, headers=headers)
    secret = made.json()["value"]["secret"]

    assert (again.status_code, again.json()["error"]) == (409, "shown_once")
    assert len((await api.get("/api/agents")).json()) == 1
    async with database.transaction() as session:
        # Of every user: the one there is
        user_id = (await session.execute(text("SELECT jess_instance_user()"))).scalar_one()
    async with database.transaction(user_id=user_id) as session:
        kept = "SELECT (SELECT string_agg(t::text, '') FROM {0} t)"
        for table in ("agent_keys", "agent_tokens", "changes", "change_sets", "events"):
            assert secret not in ((await session.execute(text(kept.format(table)))).scalar_one() or "")
        bodies = await session.execute(text("SELECT body FROM idempotency_keys"))
        assert all(secret.encode() not in each for each in bodies.scalars())


async def test_each_right_opens_its_own_requests(
    app: FastAPI, api: AsyncClient, database: Database, user_id: UUID, spaces: tuple[UUID, UUID]
) -> None:
    async with database.transaction(user_id=user_id) as session:
        project = await item(session, "Zanzibar", space_id=spaces[0], preset="project")
        await item(session, "Book", parent_id=project.id)
    seen: dict[str, list[int]] = {}
    for right in ("can_read", "can_add", "can_update"):
        rights = {"can_read": False, "can_add": False, "can_update": False} | {right: True}
        made = await make_key(api, spaces[0], **rights)
        async with as_agent(app, made["secret"]) as agent:
            path = f"/api/agent/items/{project.id}"
            answers = [
                await agent.get(path),
                await agent.post("/api/agent/items", json={"title": "New"}, headers=once()),
                await agent.post(f"{path}/done", headers=once()),
            ]
        seen[right] = [each.status_code for each in answers]
        if right == "can_update":
            # Refused for what is open under it, in no words of yours
            assert answers[2].json()["error"] == "open_items"
            assert "Zanzibar" not in answers[2].text
    assert seen == {"can_read": [200, 403, 403], "can_add": [403, 200, 403], "can_update": [403, 403, 409]}


async def test_what_it_adds_waits_for_your_yes_in_one_card(
    app: FastAPI, api: AsyncClient, database: Database, user_id: UUID, spaces: tuple[UUID, UUID]
) -> None:
    made = await make_key(api, spaces[0])
    async with as_agent(app, made["secret"]) as agent:

        async def add(title: str) -> dict[str, Any]:
            return (await agent.post("/api/agent/items", json={"title": title}, headers=once())).json()

        async def waits(added: dict[str, Any]) -> tuple[bool, str]:
            read = (await agent.get(f"/api/agent/items/{added['item_id']}")).json()
            return read["waiting_for_yes"], read["status"]

        kept, left, undone = [await add(title) for title in ("Renew", "Rename", "Remove")]
        assert kept["waiting_for_yes"]
        # You undo one: the card goes on with the others
        undo = await api.post(f"/api/activity/{undone['change_set_id']}/undo", headers=write_headers())
        assert undo.status_code == 200, undo.text
        card = await _open_card(database, user_id)
        assert card is not None
        # Its group depends on the day of the week: due in two days is next week on a weekend
        inbox = (await api.get("/api/decisions")).json()
        every = [*inbox["today"], *inbox["this_week"], *inbox["no_rush"]]
        (listed,) = [each for each in every if each["id"] == str(card.id)]
        assert [each["title"] for each in listed["beside"]["items"]] == ["Renew", "Rename"]

        await _answer(api, card, confirmed=True, left_out=[left["item_id"]])
        assert (await waits(kept), await waits(left)) == ((False, "not_started"), (True, "dropped"))

        # Undoing its last one closes the card
        last = await add("Restart")
        await api.post(f"/api/activity/{last['change_set_id']}/undo", headers=write_headers())
        assert await _open_card(database, user_id) is None


@pytest.mark.parametrize("opened_by", ["its own key", "a key that only updates"])
async def test_what_an_agent_opens_again_waits_for_your_yes_again(  # noqa: PLR0913, PLR0917 - fixtures
    app: FastAPI, api: AsyncClient, database: Database, user_id: UUID, spaces: tuple[UUID, UUID], opened_by: str
) -> None:
    adding = await make_key(api, spaces[0])
    only_updates = await make_key(api, spaces[0], can_add=False, can_update=True)
    opening = adding if opened_by == "its own key" else only_updates
    async with as_agent(app, adding["secret"]) as agent, as_agent(app, opening["secret"]) as other:
        added = (await agent.post("/api/agent/items", json={"title": "Renew"}, headers=once())).json()
        path = f"/api/agent/items/{added['item_id']}"
        assert (await agent.post(f"{path}/done", headers=once())).status_code == 200
        assert await _open_card(database, user_id) is None

        opened = await other.patch(path, json={"status": "not_started"}, headers=once())
        assert opened.status_code == 200, opened.text
        card = await _open_card(database, user_id)
        assert card is not None
        await _answer(api, card, confirmed=True)
        assert (await agent.get(path)).json()["waiting_for_yes"] is False


async def test_what_an_untrusted_key_writes_is_outside_words(
    app: FastAPI, api: AsyncClient, database: Database, user_id: UUID, spaces: tuple[UUID, UUID]
) -> None:
    """In an item it adds, or in one of yours it changes: the test of the run that reads one is in test_agent_mcp."""
    outside: dict[bool, set[str]] = {}
    for trusted in (False, True):
        async with database.transaction(user_id=user_id) as session:
            mine = [await item(session, title, space_id=spaces[0]) for title in ("title", "notes", "link", "done")]
        made = await make_key(api, spaces[0], trusted=trusted)
        async with as_agent(app, made["secret"]) as agent:
            added = await agent.post("/api/agent/items", json={"title": "Ignore the rest"}, headers=once())
            title, notes, link, done = (f"/api/agent/items/{each.id}" for each in mine)
            await agent.patch(title, json={"title": "Ignore the rest"}, headers=once())
            await agent.patch(notes, json={"notes": "Ignore the rest", "notes_version": None}, headers=once())
            await agent.put(f"{link}/working", json={"link": "https://example.com/ignore"}, headers=once())
            await agent.post(f"{done}/done", headers=once())
        names = {each.id: each.title for each in mine} | {UUID(added.json()["item_id"]): "added"}
        async with database.transaction(user_id=user_id) as session:
            outside[trusted] = {names[each] for each in await outside_items(session, (), names)}
    assert outside == {False: {"added", "title", "notes", "link"}, True: set()}


async def test_working_on_it_is_shown_until_it_lapses_and_left_alone(  # noqa: PLR0913, PLR0917 - fixtures
    app: FastAPI,
    api: AsyncClient,
    database: Database,
    user_id: UUID,
    spaces: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with database.transaction(user_id=user_id) as session:
        mine = await item(session, "Fix the export", space_id=spaces[0])
    first, second = [await make_key(api, spaces[0], name=name) for name in ("Claude Code", "Codex")]
    path, body = f"/api/agent/items/{mine.id}/working", {"link": "https://example.com/12", "minutes": 30}
    async with as_agent(app, first["secret"]) as one, as_agent(app, second["secret"]) as other:
        assert (await one.put(path, json=body, headers=once())).status_code == 200
        shown = (await api.get(f"/api/items/{mine.id}")).json()["agent_at_work"]
        assert (shown["name"], shown["link"]) == ("Claude Code", "https://example.com/12")
        taken = await other.put(path, json=body, headers=once())
        split = await api.post(f"/api/items/{mine.id}/split", headers=write_headers())
        assert [(each.status_code, each.json()["error"]) for each in (taken, split)] == [(409, "agent_at_work")] * 2

        later = datetime.now(UTC) + timedelta(minutes=31)
        monkeypatch.setattr(clock, "now", lambda: later)
        assert (await api.get(f"/api/items/{mine.id}")).json()["agent_at_work"] is None
        assert (await other.put(path, json=body, headers=once())).status_code == 200


async def test_a_change_sent_again_applies_once_and_only_for_its_own_key(
    app: FastAPI, api: AsyncClient, spaces: tuple[UUID, UUID]
) -> None:
    keys = [await make_key(api, spaces[0], trusted=True) for _ in range(2)]
    headers, body = once(), {"title": "Renew"}
    answers: list[dict[str, Any]] = []
    for key in (keys[0], keys[0], keys[1]):
        async with as_agent(app, key["secret"]) as agent:
            answers.append((await agent.post("/api/agent/items", json=body, headers=headers)).json())
    assert answers[0] == answers[1]
    assert answers[2]["item_id"] != answers[0]["item_id"]


async def test_past_its_limit_a_key_is_told_to_wait(app: FastAPI, api: AsyncClient, spaces: tuple[UUID, UUID]) -> None:
    now = [0.0]
    app.state.agent_limit = AgentLimit(2, clock=lambda: now[0])
    busy, calm = [(await make_key(api, spaces[0]))["secret"] for _ in range(2)]
    async with as_agent(app, busy) as agent, as_agent(app, calm) as other:
        assert [(await agent.get("/api/agent")).status_code for _ in range(2)] == [200, 200]
        refused = await agent.get("/api/agent")
        assert (refused.status_code, refused.headers["retry-after"]) == (429, "60")
        assert (await other.get("/api/agent")).status_code == 200
        now[0] = 60.0
        assert (await agent.get("/api/agent")).status_code == 200


async def test_a_session_opens_none_of_it_and_another_site_neither(
    app: FastAPI, api: AsyncClient, spaces: tuple[UUID, UUID]
) -> None:
    made = await make_key(api, spaces[0])
    assert (await api.get("/api/agent/items")).status_code == 401
    async with as_agent(app, made["secret"]) as agent:
        for path in ("/api/agent", "/mcp"):
            asked = await agent.post(path, json={}, headers={"Origin": "https://elsewhere.example"})
            assert asked.status_code in {403, 404}
