"""The next model of a list (tech §4.3, D212): when it takes over, with what, and when the first is back."""

import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.exceptions import UnexpectedModelBehavior
from sqlalchemy import select

from jess.ai.failures import ModelsRestError, OverLimitError, RequestRefusedError
from jess.commands.costs.ledger import Purpose
from jess.commands.models.picks import Pick
from jess.commands.models.rests import answered, rest
from jess.commands.models.roles import Role
from jess.db.database import Database
from jess.db.model_models import ModelRest
from jess.settings import JessSettings
from shared.models_contract import Place
from tests.chat_desk import chat_desk, until
from tests.fake_openrouter import LARGE, SMALL, Reply, calls, picked, says, words
from tests.model_desk import ModelDesk, model_desk

CHAT = Purpose(Role.CHAT)


class Day(BaseModel):
    day: str


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ModelDesk]:
    """The main model is the large one, then the small one."""
    async with model_desk(database, user_id, tmp_path) as desk:
        await desk.add(SMALL)
        yield desk


def busy(seconds: int) -> httpx2.Response:
    return httpx2.Response(429, headers={"retry-after": str(seconds)}, json={"error": {"code": 429}})


def asked(desk: ModelDesk) -> list[dict[str, Any]]:
    return [json.loads(each.content) for each in desk.outside.calls]


async def rests(desk: ModelDesk) -> list[ModelRest]:
    async with desk.database.transaction(user_id=desk.user) as session:
        return list((await session.scalars(select(ModelRest))).all())


async def test_a_run_goes_on_with_the_next_at_a_limit_and_is_back_with_the_first_after_its_reset(
    desk: ModelDesk,
) -> None:
    agent = Agent(await desk.calls.model(desk.user, CHAT))

    @agent.tool_plain
    def look() -> str:
        return "Friday"

    desk.outside.answers = [calls("look"), busy(600), calls("look"), says("On Friday"), says("Still")]
    start = datetime.now(UTC)

    async with agent.run_stream("Which day?") as answer:
        assert await answer.get_output() == "On Friday"

    _, refused, instead, last = asked(desk)
    assert [refused["model"], instead["model"], last["model"]] == [LARGE, SMALL, SMALL]
    assert refused["messages"] == instead["messages"]
    assert "Friday" in str(instead["messages"][-1])
    assert [each.instead for each in await desk.entries()] == [False, False, True, True]
    (row,) = await rests(desk)
    assert timedelta(seconds=689) < row.until - start < timedelta(seconds=750)  # the reset, and 90 seconds

    await desk.back()
    async with agent.run_stream("Sure?") as answer:
        assert await answer.get_output() == "Still"
    assert (asked(desk)[-1]["model"], await rests(desk)) == (LARGE, [])


async def test_a_request_refused_for_what_it_says_and_a_poor_answer_stay_with_the_first(desk: ModelDesk) -> None:
    model = await desk.calls.model(desk.user, CHAT)
    desk.outside.answers = [400]
    with pytest.raises(RequestRefusedError):
        async with Agent(model).run_stream("Good?"):
            pass
    desk.outside.answers = [calls("final_result", when="Friday"), calls("final_result", when="Monday")]
    with pytest.raises(UnexpectedModelBehavior):
        async with Agent(model, output_type=Day, retries=1).run_stream("Which day?") as answer:
            await answer.get_output()
    assert ({each["model"] for each in asked(desk)}, await rests(desk)) == ({LARGE}, [])


@pytest.mark.parametrize("status", [401, 402])
async def test_a_place_that_refuses_its_key_rests_with_all_its_models(desk: ModelDesk, status: int) -> None:
    desk.outside.answer = status
    with pytest.raises(Exception, match="OpenRouter"):
        async with Agent(await desk.calls.model(desk.user, CHAT)).run_stream("Good?"):
            pass
    assert [each["model"] for each in asked(desk)] == [LARGE]
    assert [each.model for each in await rests(desk)] == [None]


async def test_the_next_is_paid_from_the_limits_before_it_is_called_too(desk: ModelDesk) -> None:
    async with desk.database.transaction(user_id=desk.user) as session:
        await rest(session, picked(LARGE), "model_busy", None, whole_place=False)
    await desk.limit("0")
    with pytest.raises(OverLimitError):
        async with Agent(await desk.calls.model(desk.user, CHAT)).run_stream("Good?"):
            pass
    assert desk.outside.calls == []


async def test_when_all_rest_it_says_when_the_first_is_back(desk: ModelDesk) -> None:
    desk.outside.answers = [busy(3000), busy(60)]
    with pytest.raises(ModelsRestError) as stopped:
        async with Agent(await desk.calls.model(desk.user, CHAT)).run_stream("Good?"):
            pass
    assert timedelta(seconds=140) < stopped.value.until - datetime.now(UTC) < timedelta(seconds=160)


async def test_without_a_reset_it_rests_twice_as_long_each_time_up_to_an_hour(desk: ModelDesk) -> None:
    pick, waits = Pick(place=Place.OPENROUTER, model=LARGE), list[int]()

    async def fails() -> None:
        async with desk.database.transaction(user_id=desk.user) as session:
            await rest(session, pick, "model_down", None, whole_place=False)
        (row,) = await rests(desk)
        waits.append(round((row.until - datetime.now(UTC)).total_seconds() / 60))

    for _ in range(6):
        await fails()
        await desk.back()
    await fails()
    await fails()  # one that failed beside it, which counts once
    assert waits == [5, 10, 20, 40, 60, 60, 60, 60]

    async with desk.database.transaction(user_id=desk.user) as session:
        await answered(session, pick)
    await fails()
    assert waits[-1] == 5


async def test_a_cut_answer_starts_again_with_the_next_and_the_chat_has_the_new_one_alone(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with chat_desk(settings, database, user_id, tmp_path) as chats:
        await chats.models.add(SMALL)
        chats.outside.answers = [Reply([words("The half of ")], cut=True), says("Good morning")]
        chat = await chats.talk("Good?")
        reply = chat["messages"][-1]
        assert (reply["text"], reply["ended"]) == ("Good morning", "answer")
        async with chats.follow(reply["work"]["run_id"]) as events:
            seen = await until(events, "restart")
        assert seen[-1]["data"]["text"] == ""

        # With none that can answer, it says when one can
        await chats.models.wake()
        chats.outside.answers = [busy(600), busy(900)]
        chat = await chats.talk("And now?", chat["id"])
    reply = chat["messages"][-1]
    assert (reply["text"], reply["reason"]["code"]) == ("", "models_rest")
    assert re.search(r"The first is back at \d\d:\d\d$", reply["reason"]["words"])
