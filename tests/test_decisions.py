"""Decision cards through the API: an answer applies once, with its effect, never too late, and undoes as a whole."""

import asyncio
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient

from jess.api.main import create_app
from jess.commands import Actor, execute
from jess.commands.decisions.examples import ExamplePriority, example_approval, register_examples
from jess.commands.decisions.kinds import UnknownKindError
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.decisions.views import DecisionView
from jess.commands.items.lifecycle import Drop
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.conftest import write_headers
from tests.items import item, run, space

PRIORITIES = [Option(key="urgent", label="Urgent"), Option(key="low", label="Low")]


def priority_card(item_id: UUID, *, material: str = "", title: str = "How urgent is the passport?") -> RaiseDecision:
    register_examples()
    payload = ChoosePayload(title=title, options=PRIORITIES)
    return RaiseDecision(
        kind=ExamplePriority.name, matter_key=f"priority:{item_id}", material=material, payload=payload, item_id=item_id
    )


async def raise_card(database: Database, user_id: UUID, command: RaiseDecision) -> DecisionView | None:
    async with database.transaction(user_id=user_id) as session:
        return (await execute(session, command, actor=Actor.JESS)).value


async def new_item(database: Database, user_id: UUID) -> UUID:
    async with database.transaction(user_id=user_id) as session:
        return (await item(session, "Renew the passport", space_id=await space(session, "Home"))).id


async def raise_priority(database: Database, user_id: UUID) -> tuple[UUID, DecisionView]:
    item_id = await new_item(database, user_id)
    card = await raise_card(database, user_id, priority_card(item_id))
    assert card is not None
    return item_id, card


def answer(option: str, version: int = 1) -> dict[str, Any]:
    return {"version": version, "answer": {"template": "choose", "option": option}}


async def priority(api: AsyncClient, item_id: UUID) -> str | None:
    return (await api.get(f"/api/items/{item_id}")).json()["priority"]


async def test_an_answer_applies_once_and_its_undo_restores_the_data_and_reopens_the_card(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    item_id, card = await raise_priority(database, user_id)
    assert [c["id"] for c in (await api.get("/api/decisions")).json()["no_rush"]] == [str(card.id)]
    url, headers = f"/api/decisions/{card.id}/answer", write_headers()

    first = await api.post(url, json=answer("urgent"), headers=headers)
    again = await api.post(url, json=answer("urgent"), headers=headers)

    assert first.status_code == 200, first.text
    assert again.json() == first.json()
    assert (await api.get(f"/api/decisions/{card.id}")).json()["version"] == 2
    assert await priority(api, item_id) == "urgent"

    undone = await api.post(f"/api/activity/{first.json()['change_set_id']}/undo", headers=write_headers())
    assert undone.status_code == 200, undone.text
    assert await priority(api, item_id) is None
    reopened = (await api.get(f"/api/decisions/{card.id}")).json()
    assert (reopened["state"], reopened["answer"], reopened["version"]) == ("open", None, 1)

    second = await api.post(url, json=answer("low"), headers=write_headers())
    await api.patch(f"/api/items/{item_id}", json={"priority": "high"}, headers=write_headers())
    refused = await api.post(f"/api/activity/{second.json()['change_set_id']}/undo", headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "changed_since")
    assert (await api.get(f"/api/decisions/{card.id}")).json()["state"] == "answered"


async def test_of_two_answers_sent_together_one_applies_and_the_other_gets_the_current_card(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    item_id, card = await raise_priority(database, user_id)
    url = f"/api/decisions/{card.id}/answer"

    responses = await asyncio.gather(
        *(api.post(url, json=answer(option), headers=write_headers()) for option in ("urgent", "low"))
    )

    assert sorted(r.status_code for r in responses) == [200, 409]
    applied = next(r for r in responses if r.status_code == 200).json()["value"]["card"]
    refused = next(r for r in responses if r.status_code == 409).json()
    assert (refused["error"], refused["reason"], refused["current"]) == ("stale_decision", "answered", applied)
    assert await priority(api, item_id) == applied["answer"]["option"]


async def test_an_answer_whose_effect_is_refused_leaves_the_card_open(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    item_id, card = await raise_priority(database, user_id)
    async with database.transaction(user_id=user_id) as session:
        await run(session, Drop(item_id=item_id))

    refused = await api.post(f"/api/decisions/{card.id}/answer", json=answer("urgent"), headers=write_headers())

    assert (refused.status_code, refused.json()["error"]) == (409, "dropped")
    current = (await api.get(f"/api/decisions/{card.id}")).json()
    assert (current["state"], current["version"]) == ("open", 1)


async def test_an_expired_approval_counts_as_no_before_and_after_the_job_marks_it(
    api: AsyncClient, database: Database, settings: JessSettings, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        card = await example_approval(session, expired=True)
    assert card.item_id is not None
    yes = {"version": card.version, "answer": {"template": "approve", "approved": True}}

    refused = await api.post(f"/api/decisions/{card.id}/answer", json=yes, headers=write_headers())

    no = {"template": "approve", "approved": False, "dont_ask_again": None, "to_usual": None, "reason": None}
    assert (refused.status_code, refused.json()["reason"], refused.json()["current"]["answer"]) == (409, "expired", no)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    marked = (await api.get(f"/api/decisions/{card.id}")).json()
    assert (marked["state"], marked["answer"], marked["version"]) == ("expired", no, card.version + 1)
    assert (await api.get(f"/api/items/{card.item_id}")).json()["status"] != "dropped"
    assert (await api.get("/api/decisions")).json() == {"today": [], "this_week": [], "no_rush": []}


async def test_an_answer_to_a_card_that_changed_is_refused_with_the_current_card(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    item_id, card = await raise_priority(database, user_id)
    changed = await raise_card(database, user_id, priority_card(item_id, material="due moved", title="Still urgent?"))

    refused = await api.post(f"/api/decisions/{card.id}/answer", json=answer("urgent"), headers=write_headers())

    assert changed is not None
    assert changed.id == card.id
    assert (refused.status_code, refused.json()["reason"]) == (409, "changed")
    assert (refused.json()["current"]["version"], refused.json()["current"]["payload"]["title"]) == (2, "Still urgent?")
    assert await priority(api, item_id) is None


async def test_a_matter_is_raised_once_and_a_dismissed_card_stays_dismissed_until_something_material_changed(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    item_id, card = await raise_priority(database, user_id)
    same = await raise_card(database, user_id, priority_card(item_id))
    dismissed = await api.post(f"/api/decisions/{card.id}/dismiss", json={"version": 1}, headers=write_headers())

    raised_again = await raise_card(database, user_id, priority_card(item_id))
    after_a_change = await raise_card(database, user_id, priority_card(item_id, material="due moved"))

    assert same is not None
    assert (same.id, same.version) == (card.id, 1)
    assert (dismissed.status_code, raised_again) == (200, None)
    assert (await api.get(f"/api/decisions/{card.id}")).json()["state"] == "dismissed"
    assert after_a_change is not None
    assert [c["id"] for c in (await api.get("/api/decisions")).json()["no_rush"]] == [str(after_a_change.id)]


async def test_a_kind_nothing_registered_is_refused(database: Database, user_id: UUID) -> None:
    item_id = await new_item(database, user_id)
    command = priority_card(item_id).model_copy(update={"kind": "nobody.registered"})
    with pytest.raises(UnknownKindError):
        await raise_card(database, user_id, command)


def test_the_four_templates_are_separate_types_in_the_openapi_document(settings: JessSettings) -> None:
    schemas = create_app(settings).openapi()["components"]["schemas"]
    for template in ("Choose", "Approve", "Confirm", "FillIn"):
        assert {f"{template}Payload", f"{template}Answer"} <= schemas.keys()
