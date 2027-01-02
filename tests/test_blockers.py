"""What blocks an item (features §3, D220): on its page, in the plan and in a chat."""

import json
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.items.common import Preset
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.items.links import Link, LinkKind
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.time_models import Run
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.calendar_copy import NOW
from tests.chat_desk import ChatDesk, chat_desk
from tests.conftest import write_headers
from tests.fake_openrouter import calls, says
from tests.planning_desk import PlanningDesk, at, planning_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[PlanningDesk]:
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        # Nothing starts right now: a block that started never moves
        desk.busy("Call", at(24, 11), at(24, 12))
        yield desk


@pytest.fixture
async def chats(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


def blocks(blocker: UUID, blocked: UUID) -> Link:
    return Link(kind=LinkKind.BLOCKS, from_item_id=blocker, to_item_id=blocked)


async def page(desk: PlanningDesk, title: str) -> Any:  # noqa: ANN401
    return (await desk.api.api.get(f"/api/items/{desk.ids[title]}")).json()


async def test_an_item_is_planned_after_all_that_blocks_it_until_each_is_done_or_dropped(desk: PlanningDesk) -> None:
    for title in ("Invitations", "Venue", "Guests"):
        await desk.task(title)
    for blocker in ("Venue", "Guests"):
        await desk.run(blocks(desk.ids[blocker], desk.ids["Invitations"]))
    await desk.replan()
    planned = await desk.blocks()
    assert planned["Invitations"][0] >= max(planned["Venue"][1], planned["Guests"][1])

    # One that has no time holds it: the plan says which
    await desk.change("Guests", estimate_min=None)
    await desk.run(Complete(item_id=desk.ids["Venue"]))
    held = await desk.replan()
    assert held.result is not None
    waits = {each.title: each.waits_for for each in held.result.did_not_fit}
    assert waits["Invitations"] == (desk.ids["Guests"],)

    await desk.run(Drop(item_id=desk.ids["Guests"]))
    await desk.replan()
    assert "Invitations" in await desk.blocks()


async def test_a_task_in_a_project_waits_for_what_blocks_the_project_but_not_for_its_neighbor(
    desk: PlanningDesk,
) -> None:
    project = await desk.task("Party", None, preset=Preset.PROJECT)
    await desk.task("Permit", None)
    await desk.task("Invitations", parent_id=project)
    await desk.task("Venue", parent_id=project)
    await desk.run(blocks(desk.ids["Venue"], project))
    await desk.replan()
    assert {"Venue", "Invitations"} <= (await desk.blocks()).keys()
    assert (await page(desk, "Invitations"))["waits_above"] == []

    await desk.run(blocks(desk.ids["Permit"], project))
    await desk.replan()
    assert await desk.blocks() == {}
    (above,) = (await page(desk, "Invitations"))["waits_above"]
    assert (above["above"]["title"], above["blocker"]["title"]) == ("Party", "Permit")


async def test_the_page_gives_both_sides_and_changes_them_with_undo(desk: PlanningDesk) -> None:
    for title in ("Venue", "Invitations", "Menus"):
        await desk.task(title)
    await desk.replan()

    async def link(blocker: str, blocked: str) -> Any:  # noqa: ANN401
        ends = {"from_item_id": str(desk.ids[blocker]), "to_item_id": str(desk.ids[blocked])}
        return await desk.api.write("/api/links", {"kind": "blocks", **ends})

    made = [(await link("Venue", "Invitations")).json(), (await link("Invitations", "Menus")).json()]
    there = {each["direction"]: each["item"] for each in (await page(desk, "Invitations"))["links"]}
    assert (there["from"]["title"], there["to"]["title"]) == ("Venue", "Menus")
    assert there["from"]["status"] == "not_started"
    assert datetime.fromisoformat(there["from"]["starts_at"]) == (await desk.blocks())["Venue"][0]

    loop = await link("Menus", "Venue")
    assert (loop.status_code, loop.json()["error"]) == (409, "blocks_loop")
    assert [each["title"] for each in loop.json()["chain"]] == ["Menus", "Invitations", "Venue"]

    path = f"/api/links/{made[1]['value']['id']}"
    gone = (await desk.api.api.delete(path, headers=write_headers())).json()
    assert [each["direction"] for each in (await page(desk, "Invitations"))["links"]] == ["from"]
    assert (await desk.desk.undo(UUID(gone["change_set_id"]))).status_code == 200
    assert len((await page(desk, "Invitations"))["links"]) == 2


async def test_a_chat_links_what_waits_and_undo_takes_it_back(chats: ChatDesk) -> None:
    home = (await chats.write("POST", "/spaces", {"name": "Home"}))["value"]["id"]
    ids = {
        title: (await chats.write("POST", "/items", {"title": title, "space_id": home}))["value"]["id"]
        for title in ("Send the invitations", "Book the venue")
    }
    invitations, venue = ids.values()
    chats.outside.answers = [
        calls("items_search", text="venue"),
        calls("items_set_blockers", item_id=invitations, add=[venue]),
        says("Linked"),
    ]
    chat = await chats.talk("The invitations wait for the venue")

    (link,) = (await chats.read(f"/items/{invitations}"))["links"]
    assert (link["direction"], link["item"]["title"]) == ("from", "Book the venue")
    change = chat["messages"][-1]["work"]["change_set_id"]
    await chats.write("POST", f"/activity/{change}/undo")
    assert (await chats.read(f"/items/{invitations}"))["links"] == []


async def test_a_loop_refused_in_a_run_names_it_with_someone_elses_words_marked(desk: PlanningDesk) -> None:
    await desk.task("Venue")
    await desk.task("Zanzibar menus", tainted=True)
    await desk.task("Invitations")
    await desk.run(blocks(desk.ids["Zanzibar menus"], desk.ids["Invitations"]))
    await desk.run(blocks(desk.ids["Venue"], desk.ids["Zanzibar menus"]))

    async with agent_run(desk.work, desk.client) as held:
        wanted = {"item_id": str(desk.ids["Venue"]), "add": [str(desk.ids["Invitations"])]}
        refused = await call_tool(held, "items_set_blockers", wanted)

    assert (refused.status, refused.content["error"]) == ("refused", "blocks_loop"), refused.content
    # The words of one are someone else's: all that names them is held back until they are checked, and taints the run
    assert "Zanzibar" not in json.dumps(refused.content)
    (kept,) = await desk.desk.rows(Run)
    assert kept.tainted
