"""A search of the web by the models' provider (tech §4.7): its results, its fee, and the limit that stops it."""

import json
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.ai.failures import ModelBusyError, OverLimitError, UnreadableAnswerError
from jess.ai.metering import WEB_SEARCH
from jess.ai.web_search import ProviderResult, provider_search
from jess.commands.costs.ledger import Purpose
from jess.commands.models.roles import Role
from jess.db.database import Database
from tests.fake_openrouter import LARGE, Reply
from tests.model_desk import ModelDesk, model_desk

QUERY = "opening hours of the tile museum"


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ModelDesk]:
    async with model_desk(database, user_id, tmp_path) as desk:
        yield desk


async def _search(desk: ModelDesk) -> list[ProviderResult]:
    return await provider_search(desk.database, desk.secrets, desk.user, Purpose(Role.RESEARCH), QUERY)


def _cited(url: str, **given: str) -> dict[str, Any]:
    return {"type": "url_citation", "url_citation": {"url": url, "start_index": 0, "end_index": 0} | given}


def _answer(*annotations: dict[str, Any], **usage: float) -> Reply:
    message = {"role": "assistant", "content": "See https://made-up.example", "annotations": annotations}
    choice = {"index": 0, "message": message, "finish_reason": "length"}
    return Reply([json.dumps({"choices": [choice], "usage": usage}).encode()])


async def test_the_results_are_the_pages_attached_and_the_cost_is_the_providers(desk: ModelDesk) -> None:
    desk.outside.answer = _answer(
        _cited("https://tiles.example/hours", title="Hours", content="Open from 10."),
        _cited("https://tiles.example/hours", title="Again"),
        _cited("javascript:alert(1)", title="No page"),
        _cited("https://[broken", title="No address"),
        {"type": "file", "file": {}},
        _cited("http://town.example/museums"),
        prompt_tokens=900,
        completion_tokens=16,
        cost=0.0109,
    )

    assert await _search(desk) == [
        ProviderResult("https://tiles.example/hours", "Hours", "Open from 10."),
        ProviderResult("http://town.example/museums", "", ""),
    ]

    (call,) = desk.outside.calls
    asked = json.loads(call.content)
    assert (asked["model"], asked["plugins"], asked["messages"][-1]["content"]) == (LARGE, [WEB_SEARCH], QUERY)
    (entry,) = await desk.entries()
    assert (entry.role, entry.cost, entry.estimated, entry.typed) == ("research", Decimal("0.0109"), False, False)


async def test_a_search_with_no_room_for_its_fee_is_not_sent(desk: ModelDesk) -> None:
    # The model reads its whole context of 1000 tokens and writes 16: $0.00432, and $0.007 for the search
    await desk.limit("0.01")
    with pytest.raises(OverLimitError):
        await _search(desk)
    assert (desk.outside.calls, await desk.entries()) == ([], [])

    await desk.limit("0.02")
    desk.outside.answer = _answer()
    assert await _search(desk) == []
    # No cost said: it counts at its most, the fee included
    (entry,) = await desk.entries()
    assert (entry.cost, entry.estimated) == (Decimal("0.01132"), True)


async def test_a_failed_search_is_a_calls_failure_and_is_not_tried_again(desk: ModelDesk) -> None:
    desk.outside.answers = [429, Reply([b'{"error": {"code": 502, "message": "no"}}'])]
    with pytest.raises(ModelBusyError):
        await _search(desk)
    with pytest.raises(UnreadableAnswerError):
        await _search(desk)
    assert len(desk.outside.calls) == 2
