"""What models cost (features §21): the meter, the month's breakdown, the limits and the card near one."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text

from jess.ai.billing import Bill
from jess.ai.metering import ByCharge, Meter, Price, bounds_of
from jess.commands import Actor, execute
from jess.commands.costs.ledger import OverLimit, Purpose, Reserved, Used, reserve, settle
from jess.commands.costs.limits import month_start, next_month
from jess.commands.items.common import Preset
from jess.commands.items.create import CreateItem
from jess.commands.models.roles import Role
from jess.commands.settings import ChangeSettings
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from tests.conftest import write_headers
from tests.fake_openrouter import picked


@dataclass
class Ledger:
    api: AsyncClient
    database: Database
    user: UUID

    async def spend(self, cost: str, purpose: Purpose, model: str = "cedar/large") -> None:
        async with self.database.transaction(user_id=self.user) as session:
            entry = await reserve(session, purpose, picked(model), Decimal(cost), typed=True)
            assert isinstance(entry, Reserved)
            await settle(session, entry.entry_id, Used(Decimal(cost)))

    async def get(self, path: str) -> Any:  # noqa: ANN401
        answer = await self.api.get(path)
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def limit(self, amount: float | None, **target: str) -> Any:  # noqa: ANN401
        body = {"target": target, "amount": amount}
        return await self.api.put("/api/costs/limits", json=body, headers=write_headers())

    async def cards(self) -> list[dict[str, Any]]:
        return [card for group in (await self.get("/api/decisions")).values() for card in group]


@pytest.fixture
async def ledger(api: AsyncClient, database: Database, user_id: UUID) -> Ledger:
    return Ledger(api, database, user_id)


async def test_the_month_is_metered_and_broken_down_by_use_space_and_model(ledger: Ledger) -> None:
    async with ledger.database.transaction(user_id=ledger.user) as session:
        space = (await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)).value.id
        await reserve(session, Purpose(Role.CHAT), picked("cedar/large"), Decimal("0.5"), typed=False)
    await ledger.spend("2", Purpose(Role.CHAT, space_id=space))
    await ledger.spend("1", Purpose(Role.CLASSIFIER, routine="models.prices"), "cedar/small")

    meter, spent = await ledger.get("/api/costs"), await ledger.get("/api/costs/breakdown")

    assert (meter["used"], meter["under_way"], meter["limit"], meter["level"]) == (3.5, 0.5, 20, "ok")
    assert spent["total"] == 3.5
    lines = {
        name: [(each["key"], each["cost"], each["calls"]) for each in spent[name]]
        for name in spent
        if name[:3] == "by_"
    }
    assert lines == {
        "by_use": [("chat", 2.5, 2), ("models.prices", 1, 1)],
        "by_space": [(str(space), 2, 1), (None, 1.5, 2)],
        "by_model": [("cedar/large", 2.5, 2), ("cedar/small", 1, 1)],
    }
    assert (await ledger.get("/api/costs/breakdown?month=2020-02-10"))["total"] == 0


async def test_a_task_a_project_a_routine_and_its_run_say_what_they_cost(ledger: Ledger) -> None:
    async with ledger.database.transaction(user_id=ledger.user) as session:
        space = (await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)).value.id

        async def item(title: str, parent: UUID | None = None, preset: Preset = Preset.TASK) -> UUID:
            command = CreateItem(space_id=space, title=title, preset=preset, parent_id=parent)
            return (await execute(session, command, actor=Actor.YOU)).value.id

        project = await item("Workshop", preset=Preset.PROJECT)
        task = await item("Slides", project)
        part = await item("Pictures", task)
        run = uuid7()
        tried = {"id": run, "user": ledger.user}
        await session.execute(
            text(
                "INSERT INTO runs (id, user_id, kind, routine, trigger, status, job_id, started_at) "
                "VALUES (:id, :user, 'script', 'models.prices', 'test_fire', 'running', 1, now())"
            ),
            tried,
        )
    await ledger.spend("3", Purpose(Role.DRAFTING, item_id=task))
    async with ledger.database.transaction(user_id=ledger.user) as session:
        await session.execute(text("UPDATE cost_entries SET created_at = created_at - interval '32 days'"))
    await ledger.spend("1", Purpose(Role.DRAFTING, item_id=part))
    await ledger.spend("0.5", Purpose(Role.CHAT, project_id=project))
    await ledger.spend("0.25", Purpose(Role.CLASSIFIER, routine="models.prices", run_id=run))

    assert await ledger.get(f"/api/costs/items/{task}") == {"this_month": 1, "total": 4}
    assert await ledger.get(f"/api/costs/items/{project}") == {"this_month": 1.5, "total": 4.5}
    assert (await ledger.api.get(f"/api/costs/items/{space}")).status_code == 404
    routines = {each["routine"]: each for each in await ledger.get("/api/automations")}
    prices = routines["models.prices"]
    assert (prices["cost"], [each["cost"] for each in prices["runs"]]) == (0.25, [0.25])


async def test_a_limit_is_set_listed_and_removed(ledger: Ledger) -> None:
    async with ledger.database.transaction(user_id=ledger.user) as session:
        space = (await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)).value.id
    await ledger.spend("9", Purpose(Role.CHAT, space_id=space))

    assert (await ledger.limit(10, space_id=str(space))).status_code == 200
    listed = await ledger.get("/api/costs/limits")
    assert [(each["name"], each["amount"], each["used"], each["level"]) for each in listed] == [
        ("everything", 20, 9, "ok"),
        ("Work", 10, 9, "near"),
    ]

    assert len((await ledger.limit(None, space_id=str(space))).json()["value"]) == 1
    assert (await ledger.limit(5, space_id=str(ledger.user))).status_code == 404
    assert (await ledger.limit(5, space_id=str(space), routine="models.prices")).status_code == 422


async def test_one_card_warns_at_80_percent_then_at_the_limit_and_raises_it(ledger: Ledger) -> None:
    await ledger.spend("15.99", Purpose(Role.CHAT))
    assert await ledger.cards() == []

    await ledger.spend("0.01", Purpose(Role.CHAT))
    await ledger.spend("0.01", Purpose(Role.CHAT))
    (near,) = await ledger.cards()

    await ledger.spend("3.99", Purpose(Role.CHAT))
    (reached,) = await ledger.cards()
    assert (reached["id"], reached["version"]) == (near["id"], near["version"] + 1)

    answer = {"version": reached["version"], "answer": {"template": "choose", "option": "raise"}}
    done = await ledger.api.post(f"/api/decisions/{reached['id']}/answer", json=answer, headers=write_headers())
    assert done.status_code == 200, done.text
    assert (await ledger.get("/api/costs"))["limit"] == 30
    assert await ledger.cards() == []


async def test_a_call_with_no_room_has_a_card_of_its_own_and_the_limits_comes_once_it_is_reached(
    ledger: Ledger,
) -> None:
    await ledger.limit(1)

    async def refused(worst: str) -> None:
        async with ledger.database.transaction(user_id=ledger.user) as session:
            entry = await reserve(session, Purpose(Role.CHAT), picked("cedar/large"), Decimal(worst), typed=False)
        assert isinstance(entry, OverLimit)

    await refused("1.2")
    (no_room,) = await ledger.cards()
    keep = {"version": no_room["version"], "answer": {"template": "choose", "option": "keep"}}
    done = await ledger.api.post(f"/api/decisions/{no_room['id']}/answer", json=keep, headers=write_headers())
    assert done.status_code == 200, done.text

    # A call under way fills the limit for a moment: nothing is spent yet, and the card was answered
    async with ledger.database.transaction(user_id=ledger.user) as session:
        under_way = await reserve(session, Purpose(Role.CHAT), picked("cedar/large"), Decimal(1), typed=False)
        assert isinstance(under_way, Reserved)
    await refused("0.1")
    assert await ledger.cards() == []

    async with ledger.database.transaction(user_id=ledger.user) as session:
        await settle(session, under_way.entry_id, Used(Decimal(1)))
    (reached,) = await ledger.cards()
    assert reached["id"] != no_room["id"]


async def test_a_call_that_costs_nothing_passes_a_limit_and_keeps_its_tokens(ledger: Ledger) -> None:
    await ledger.limit(0)
    async with ledger.database.transaction(user_id=ledger.user) as session:
        entry = await reserve(session, Purpose(Role.CHAT), picked("cedar/large"), None, typed=False)
    assert isinstance(entry, Reserved)

    bill = Bill(ledger.database, ledger.user, entry.entry_id, free=True)
    await bill.settle(Used(Decimal(2), read_tokens=30, written_tokens=4))

    async with ledger.database.transaction(user_id=ledger.user) as session:
        kept = await session.execute(text("SELECT reserved, cost, read_tokens, written_tokens FROM cost_entries"))
    assert kept.one() == (0, 0, 30, 4)
    assert (await ledger.get("/api/costs"))["used"] == 0


async def test_a_limit_goes_whatever_its_project_became(ledger: Ledger) -> None:
    async with ledger.database.transaction(user_id=ledger.user) as session:
        space = (await execute(session, CreateSpace(name="Work"), actor=Actor.YOU)).value.id
        project = CreateItem(space_id=space, title="Workshop", preset=Preset.PROJECT)
        project_id = str((await execute(session, project, actor=Actor.YOU)).value.id)
    assert (await ledger.limit(5, project_id=project_id)).status_code == 200
    changed = await ledger.api.patch(f"/api/items/{project_id}", json={"preset": "task"}, headers=write_headers())
    assert changed.status_code == 200, changed.text

    assert (await ledger.limit(5, project_id=project_id)).status_code == 404
    assert len((await ledger.limit(None, project_id=project_id)).json()["value"]) == 1
    assert (await ledger.limit(None, project_id=project_id)).status_code == 404


async def test_a_month_starts_at_midnight_at_home_and_forgets_the_last(ledger: Ledger) -> None:
    await ledger.spend("3", Purpose(Role.CHAT))
    async with ledger.database.transaction(user_id=ledger.user) as session:
        await execute(session, ChangeSettings(home_time_zone="Pacific/Auckland"), actor=Actor.YOU)
        start = await month_start(session, datetime(2026, 12, 31, 12, tzinfo=UTC))
        assert (start.astimezone(UTC), next_month(start).date().isoformat()) == (
            datetime(2026, 12, 31, 11, tzinfo=UTC),
            "2027-02-01",
        )
        await session.execute(text("UPDATE cost_entries SET created_at = created_at - interval '32 days'"))
    assert (await ledger.get("/api/costs"))["used"] == 0


PRICE = Price(
    Decimal("0.01"),
    Decimal("0.1"),
    Decimal(1),
    context_tokens=1000,
    max_written_tokens=50,
    plain=Decimal("0.01"),
    cached=Decimal("0.01"),
)


@pytest.mark.parametrize(
    ("body", "size", "worst"),
    [
        ({}, 100, "7"),  # 100 read, the model's 50 written, one call
        ({"max_tokens": 10}, 100, "3"),
        ({"max_tokens": 80}, 100, "7"),
        ({"max_tokens": 10}, 5000, "12"),  # no more than its context
    ],
)
def test_the_worst_case_is_bounded_by_the_request_and_the_model(body: dict[str, Any], size: int, worst: str) -> None:
    assert bounds_of(PRICE, body, size).worst == Decimal(worst)


def test_the_cost_said_is_read_wherever_the_parts_end_with_your_own_providers_share() -> None:
    said = (
        b': waiting\n\ndata: {"choices": [], "usage": {"cost": 0.5, "is_byok": true, "prompt_tokens": 3,'
        b' "cost_details": {"upstream_inference_cost": 2}}}\n\ndata: [DONE]\n\n'
    )
    meter = Meter(bounds_of(PRICE, {}, 30), ByCharge(), streamed=True)
    for start in range(0, len(said), 7):
        meter.feed(said[start : start + 7])
    assert meter.used() == Used(Decimal("2.5"), 3, None)
