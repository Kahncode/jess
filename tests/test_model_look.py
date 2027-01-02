"""The monthly look at models (D160): what is worth a card, what it would have cost, and that only your answer changes one."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text

from jess.commands import Actor, execute
from jess.commands.costs.ledger import Purpose, Reserved, Used, reserve, settle
from jess.commands.costs.limits import month_start
from jess.commands.models import daily, look
from jess.commands.models.choosing import PickModels
from jess.commands.models.prices import read_prices
from jess.commands.models.roles import Role
from jess.commands.runs.registry import RunResult
from jess.db.database import Database
from jess.settings import get_settings
from tests.conftest import write_headers
from tests.fake_openrouter import FINDER, LARGE, SEEKER, SMALL, embedder, listed, offer, picked
from tests.model_desk import ModelDesk, model_desk, reach

NEXT = "cedar/next"
A_MILLION = 1_000_000


def scored(
    model: str,
    score: object,
    prompt: str = "0.000004",
    completion: str = "0.00002",
    **given: Any,  # noqa: ANN401
) -> dict[str, Any]:
    return listed(model, prompt, completion, benchmarks={"artificial_analysis": {"intelligence_index": score}}, **given)


@dataclass
class Looking:
    desk: ModelDesk
    api: AsyncClient

    async def used(self, read: int, written: int, role: Role = Role.CHAT, model: str = LARGE) -> None:
        """A call of last month."""
        async with self.desk.database.transaction(user_id=self.desk.user) as session:
            entry = await reserve(session, Purpose(role), picked(model), Decimal(1), typed=True)
            assert isinstance(entry, Reserved)
            await settle(session, entry.entry_id, Used(Decimal(1), read, written))
            at = await month_start(session) - timedelta(days=3)
            await session.execute(
                text("UPDATE cost_entries SET created_at = :at WHERE id = :id"), {"at": at, "id": entry.entry_id}
            )

    async def look(self, *models: dict[str, Any], month_later: bool = False) -> list[dict[str, Any]]:
        """The month's look at this list, then the open cards."""
        self.desk.outside.models = list(models)
        async with self.desk.database.transaction(user_id=self.desk.user) as session:
            at = await month_start(session)
            if month_later:
                # What was used three days before this month's start was, a month later, near its end
                at += timedelta(days=35)
                await session.execute(text("UPDATE cost_entries SET created_at = created_at + interval '31 days'"))
            await read_prices(session, self.desk.secrets)
            await look.look(session, at)
        return await self.cards()

    async def endings(self, *models: dict[str, Any]) -> list[dict[str, Any]]:
        """The day's read of this list, then the open cards."""
        self.desk.outside.models = list(models)
        async with self.desk.database.transaction(user_id=self.desk.user) as session:
            await read_prices(session, self.desk.secrets)
            await look.tell_endings(session)
        return await self.cards()

    async def cards(self) -> list[dict[str, Any]]:
        groups = (await self.api.get("/api/decisions")).json()
        return [card | {"group": group} for group, cards in groups.items() for card in cards]

    async def answer(self, card: dict[str, Any], option: str) -> dict[str, Any]:
        body = {"version": card["version"], "answer": {"template": "choose", "option": option}}
        answered = await self.api.post(f"/api/decisions/{card['id']}/answer", json=body, headers=write_headers())
        assert answered.status_code == 200, answered.text
        return answered.json()

    async def main(self) -> str:
        return (await self.api.get("/api/models/roles")).json()["main"][0]["model"]


@pytest.fixture
async def looking(api: AsyncClient, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Looking]:
    async with model_desk(database, user_id, tmp_path) as desk:
        yield Looking(desk, api)


async def test_the_card_says_what_last_months_tokens_cost_at_the_new_price_and_only_a_yes_changes_the_model(
    looking: Looking,
) -> None:
    await looking.used(A_MILLION, 200_000)
    await looking.used(500_000, 60_000, Role.PLANNING)
    # Neither the cheap model's calls nor those of another model count
    await looking.used(A_MILLION, A_MILLION, Role.SUMMARIES, SMALL)
    await looking.used(A_MILLION, A_MILLION, Role.CHAT, SMALL)

    [card] = await looking.look(scored(LARGE, 52), scored(NEXT, 58, "0.000003", "0.000015"))

    beside = card["beside"]
    assert (card["group"], card["decide_by"], beside["slot"]) == ("no_rush", None, "main")
    assert (beside["yours"]["score"], beside["other"]["score"]) == (52, 58)
    # 1.5M read and 260k written, at $4 and $20, then at $3 and $15
    assert beside["yours"]["last_month"] == pytest.approx(11.2)
    assert beside["other"]["last_month"] == pytest.approx(8.4)
    assert (beside["better"], beside["costs_less"]) == (True, True)
    assert await looking.main() == LARGE

    answered = await looking.answer(card, "use")
    assert (await looking.main(), await looking.cards()) == (NEXT, [])
    undone = await looking.api.post(f"/api/activity/{answered['change_set_id']}/undo", headers=write_headers())
    assert undone.status_code == 200, undone.text
    assert await looking.main() == LARGE
    assert [each["id"] for each in await looking.cards()] == [card["id"]]


CHEAP_AND_GOOD = scored(NEXT, 58, "0.000001", "0.000005")


@pytest.mark.parametrize(
    ("yours", "other"),
    [
        pytest.param(scored(LARGE, 52), listed(NEXT, "0.000001", "0.000005"), id="no score"),
        pytest.param(listed(LARGE, "0.000004", "0.00002"), CHEAP_AND_GOOD, id="yours has no score"),
        pytest.param(scored(LARGE, 52), CHEAP_AND_GOOD | {"benchmarks": []}, id="scores of another shape"),
        pytest.param(scored(LARGE, 52), scored(NEXT, "best", "0.000001", "0.000005"), id="a score that is no number"),
        pytest.param(scored(LARGE, 52), scored(NEXT, 0.004, "0.000001", "0.000005"), id="a score kept as zero"),
        pytest.param(scored(LARGE, 52), scored(NEXT, 58, "0", "0"), id="free"),
        pytest.param(scored(LARGE, 52), scored(NEXT, 58, "0.000001", "0"), id="half a price"),
        pytest.param(scored(LARGE, 52), CHEAP_AND_GOOD | {"pricing": {"prompt": "0.000001"}}, id="no price"),
        pytest.param(scored(LARGE, 52), CHEAP_AND_GOOD | {"supported_parameters": []}, id="no tools"),
        pytest.param(scored(LARGE, 52), CHEAP_AND_GOOD | {"context_length": 500}, id="holds less"),
        pytest.param(scored(LARGE, 52), CHEAP_AND_GOOD | {"expiration_date": "2030-01-31"}, id="ends itself"),
        pytest.param(scored(LARGE, 52), CHEAP_AND_GOOD | {"id": f"{NEXT}:batch"}, id="a variant"),
        pytest.param(
            scored(LARGE, 52, architecture={"input_modalities": ["text", "image"], "output_modalities": ["text"]}),
            CHEAP_AND_GOOD,
            id="can't see",
        ),
        pytest.param(scored(LARGE, 52), scored(NEXT, 56), id="only a little better"),
        pytest.param(scored(LARGE, 52), scored(NEXT, 58, "0.000005", "0.000025"), id="better and dearer"),
        pytest.param(scored(LARGE, 52), scored(NEXT, 52, "0.0000035", "0.0000175"), id="only a little cheaper"),
        pytest.param(scored(LARGE, 52), scored(NEXT, 49, "0.000001", "0.000005"), id="cheaper and worse"),
    ],
)
async def test_nothing_is_suggested_that_the_role_cannot_use_or_that_is_not_clearly_worth_it(
    looking: Looking, yours: dict[str, Any], other: dict[str, Any]
) -> None:
    await looking.used(A_MILLION, 200_000)
    assert await looking.look(yours, other) == []


async def test_one_card_a_month_for_the_change_worth_most_with_a_name_that_is_only_text(looking: Looking) -> None:
    await looking.used(A_MILLION, 200_000)
    # Its main model could save more than the cheap one
    await looking.used(A_MILLION, 200_000, Role.SUMMARIES, SMALL)
    name = "<img src=x onerror=alert(1)> [link](javascript:alert(1))"
    models = (
        scored(LARGE, 52),
        scored(SMALL, 30, "0.000002", "0.00001"),
        scored("cedar/tiny", 30, "0.0000001", "0.0000005"),
        scored(NEXT, 51, "0.000001", "0.000005", name=name),
    )

    [card] = await looking.look(*models)
    assert card["beside"]["slot"] == "main"
    assert card["payload"]["title"] == f"Use {name} as your main model?"
    assert "<" not in card["payload"]["line"]

    await looking.answer(card, "keep")
    assert await looking.main() == LARGE
    # The cheap one's has to wait for another month
    assert await looking.look(*models) == []
    [another] = await looking.look(*models, month_later=True)
    assert another["beside"]["slot"] == "cheap"


@pytest.mark.parametrize(
    ("changed", "again"),
    [
        (scored(NEXT, 58, "0.000003", "0.000015"), False),
        (scored(NEXT, 59, "0.000003", "0.000015"), True),
        (scored(NEXT, 58, "0.0000025", "0.000015"), True),
    ],
)
async def test_a_model_declined_comes_back_only_once_its_price_or_its_score_changed(
    looking: Looking, changed: dict[str, Any], *, again: bool
) -> None:
    await looking.used(A_MILLION, 200_000)
    [card] = await looking.look(scored(LARGE, 52), scored(NEXT, 58, "0.000003", "0.000015"))
    await looking.answer(card, "keep")
    assert len(await looking.look(scored(LARGE, 52), changed, month_later=True)) == again


async def test_a_model_declined_is_not_suggested_when_yours_ends_unless_it_changed(looking: Looking) -> None:
    await looking.used(A_MILLION, 200_000)
    [card] = await looking.look(scored(LARGE, 52), scored(NEXT, 58))
    await looking.answer(card, "keep")

    ending, dearer = scored(LARGE, 52, expiration_date="2030-01-31"), scored("cedar/dear", 60, "0.00001", "0.00005")
    [instead] = await looking.endings(ending, scored(NEXT, 58), dearer)
    assert instead["beside"]["other"]["model"] == "cedar/dear"
    await looking.answer(instead, "keep")
    [changed] = await looking.endings(ending | {"expiration_date": "2030-02-28"}, scored(NEXT, 59), dearer)
    assert changed["beside"]["other"]["model"] == NEXT


async def test_a_card_about_a_model_you_changed_yourself_closes_and_is_no_no(looking: Looking) -> None:
    await looking.used(A_MILLION, 200_000)
    models = (scored(LARGE, 52), scored(SMALL, 20), scored(NEXT, 58))
    assert len(await looking.look(*models)) == 1
    async with looking.desk.database.transaction(user_id=looking.desk.user) as session:
        await execute(session, PickModels(main=picked(SMALL)), actor=Actor.YOU)
    assert await looking.cards() == []
    async with looking.desk.database.transaction(user_id=looking.desk.user) as session:
        await execute(session, PickModels(main=picked(LARGE)), actor=Actor.YOU)
    assert len(await looking.look(*models, month_later=True)) == 1


async def test_a_model_that_ends_has_a_card_at_once_with_a_date_to_decide_by_until_it_no_longer_does(
    looking: Looking,
) -> None:
    ends = date(2030, 1, 31)
    ending = scored(LARGE, 52, expiration_date=ends.isoformat())
    others = (
        scored("cedar/dear", 60, "0.00001", "0.00005"),
        scored(NEXT, 51),
        listed("cedar/unknown", "0.000004", "0.00002"),
    )

    [card] = await looking.endings(ending, *others)
    assert (card["beside"]["other"]["model"], card["beside"]["ends_on"]) == (NEXT, "2030-01-31")
    assert datetime.fromisoformat(card["decide_by"]) < datetime(2030, 1, 31, tzinfo=UTC)

    await looking.answer(card, "keep")
    assert await looking.endings(ending, *others) == []
    [later] = await looking.endings(ending | {"expiration_date": "2030-02-28"}, *others)
    assert later["beside"]["ends_on"] == "2030-02-28"
    assert await looking.endings(scored(LARGE, 52, expiration_date="soon"), *others) == []


async def test_in_place_of_an_embeddings_model_only_one_that_keeps_nothing_is_suggested(looking: Looking) -> None:
    outside = looking.desk.outside
    # Nobody offers the cheapest without keeping what it reads
    outside.embedders = [
        embedder(FINDER, "0.00000002") | {"expiration_date": "2030-01-31"},
        embedder("cedar/keeper", "0.00000001"),
        embedder("cedar/free", "0"),
        embedder(SEEKER, "0.0000001"),
    ]
    outside.private.append(offer("cedar/free", "0"))
    path = "/api/models/roles/embeddings"
    chosen = await looking.api.put(
        path, json={"model": {"place": "openrouter", "model": FINDER}}, headers=write_headers()
    )
    assert chosen.status_code == 200, chosen.text

    [card] = await looking.endings(*outside.models)
    assert card["beside"]["other"]["model"] == SEEKER
    await looking.answer(card, "use")
    roles = (await looking.api.get("/api/models/roles")).json()["roles"]
    assert {each["role"]: [own["model"] for own in each["own"]] for each in roles}["embeddings"] == [SEEKER]


async def test_the_daily_read_turns_the_look_on_and_it_comes_on_the_first_of_each_month(
    looking: Looking, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings().model_copy(update={"secrets": reach(looking.desk.secrets)})
    for module in (daily, look):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    await looking.used(A_MILLION, 200_000)
    looking.desk.outside.models = [scored(LARGE, 52), scored(NEXT, 58)]
    async with looking.desk.database.transaction(user_id=looking.desk.user) as session:
        assert (await daily.ROUTINE.script(session)).result is RunResult.SILENT
        tried = await session.execute(text("SELECT trigger FROM runs WHERE routine = 'models.look'"))
        assert tried.scalars().all() == ["test_fire"]
        results = [(await look.ROUTINE.script(session)).result for _ in range(2)]
    assert results == [RunResult.DELIVER, RunResult.SILENT]
    assert "models.look" in {each["routine"] for each in (await looking.api.get("/api/automations")).json()}
    after = [datetime(2026, 12, 1, 11, tzinfo=UTC), datetime(2026, 12, 1, 12, tzinfo=UTC)]
    assert [look.ROUTINE.next_time(each) for each in after] == [
        datetime(2026, 12, 1, 12, tzinfo=UTC),
        datetime(2027, 1, 1, 12, tzinfo=UTC),
    ]
