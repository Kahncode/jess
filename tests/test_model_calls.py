"""A model's calls (tech §4.3, §4.7): through `secrets`, paid from the limits before they leave, settled after."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from pydantic_ai import Agent
from structlog.testing import capture_logs

from jess.ai.failures import (
    AnswerCutError,
    ModelCallError,
    ModelGoneError,
    ModelKeyRefusedError,
    ModelsRestError,
    NoCreditError,
    NoModelKeyError,
    NoModelPickedError,
    OverLimitError,
    RequestRefusedError,
    UnreadableAnswerError,
    VaultUnreachableError,
)
from jess.ai.typed import TypedTurn
from jess.commands import Actor, execute, undo
from jess.commands.activity import ActivityFilter, read_activity
from jess.commands.costs.ledger import Purpose
from jess.commands.items.common import Preset
from jess.commands.items.create import CreateItem
from jess.commands.models.prices import Listed, save_prices
from jess.commands.models.roles import Role
from jess.commands.secrets.recording import record_secret_events
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess_secrets.broker import Broker
from tests.fake_openrouter import KEY, LARGE, REPLY, SMALL, Reply, event, words
from tests.model_desk import ModelDesk, model_desk

TURN = TypedTurn()
CHAT = Purpose(Role.CHAT)


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ModelDesk]:
    async with model_desk(database, user_id, tmp_path) as desk:
        yield desk


async def _ask(desk: ModelDesk, purpose: Purpose = CHAT, turn: TypedTurn | None = None) -> str:
    """One call, streamed, as the chat makes them."""
    async with Agent(await desk.calls.model(desk.user, purpose, turn=turn)).run_stream("Good?") as answer:
        return await answer.get_output()


async def test_a_reply_streams_through_secrets_and_the_key_never_reaches_jess(
    desk: ModelDesk, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    # The service repeats the key, split between two parts
    text = words(f"Good {KEY} ")
    middle = text.index(KEY.encode()) + 7
    gate = asyncio.Event()
    desk.outside.answer = Reply([words("So. "), text[:middle], text[middle:], *REPLY[1:]], gate=gate)
    caplog.set_level(logging.DEBUG)
    seen: list[str] = []

    with capture_logs() as events:
        async with asyncio.timeout(20):
            agent = Agent(await desk.calls.model(desk.user, CHAT))
            async with agent.run_stream("Good?") as answer:
                async for part in answer.stream_text(delta=True, debounce_by=None):
                    seen.append(part)
                    gate.set()  # the rest leaves only once the first word was read

    assert "".join(seen) == "So. Good [secret] morning"
    (call,) = desk.outside.calls
    assert call.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in repr(events) + caplog.text + "".join(capsys.readouterr()) + repr(os.environ)
    (entry,) = await desk.entries()
    assert (entry.model, entry.cost, entry.estimated) == (LARGE, Decimal("0.00008"), False)
    assert (entry.read_tokens, entry.written_tokens) == (10, 2)


async def test_a_whole_answer_is_read_and_paid_for_too(desk: ModelDesk) -> None:
    message = {"role": "assistant", "content": "Yes"}
    choice = {"index": 0, "message": message, "finish_reason": "stop", "native_finish_reason": "stop"}
    body = event(
        object="chat.completion",
        choices=[choice],
        usage={
            "prompt_tokens": 9,
            "completion_tokens": 1,
            "total_tokens": 10,
            "cost": 0.00005,
        },
    ).removeprefix(b"data: ")
    desk.outside.answer = Reply([body])

    answer = await Agent(await desk.calls.model(desk.user, Purpose(Role.CLASSIFIER))).run("Good?")

    assert answer.output == "Yes"
    (entry,) = await desk.entries()
    assert (entry.model, entry.role, entry.cost) == (SMALL, "classifier", Decimal("0.00005"))


async def test_at_the_limit_a_background_call_is_refused_unsent_and_a_typed_turn_is_answered(desk: ModelDesk) -> None:
    await desk.limit("0")

    with pytest.raises(OverLimitError):
        await _ask(desk)
    assert (desk.outside.calls, await desk.entries()) == ([], [])

    assert await _ask(desk, turn=TURN) == "Good morning"
    assert [entry.typed for entry in await desk.entries()] == [True]


async def test_two_calls_at_once_cannot_both_take_the_last_of_a_limit(desk: ModelDesk) -> None:
    # A call's worst case is under a cent, and more than half of one: 100 tokens written
    await _list_only(desk, desk.outside.models[0] | {"pricing": {"prompt": "0", "completion": "0.00006"}})
    await desk.limit("0.01")
    gate = asyncio.Event()
    desk.outside.answer = Reply(REPLY, gate=gate)

    async def ask() -> str:
        try:
            return await _ask(desk)
        except OverLimitError:
            gate.set()  # the other holds its reservation until this one is refused
            return "refused"

    async with asyncio.timeout(20):
        assert sorted(await asyncio.gather(ask(), ask())) == ["Good morning", "refused"]
    assert len(desk.outside.calls) == 1


async def _list_only(desk: ModelDesk, model: dict[str, Any]) -> None:
    async with desk.database.transaction(user_id=desk.user) as session:
        await save_prices(session, [Listed.model_validate(model)])


@pytest.mark.parametrize("on", ["space", "project", "routine"])
async def test_a_limit_on_one_thing_stops_its_background_calls_alone(desk: ModelDesk, on: str) -> None:
    async with desk.database.transaction(user_id=desk.user) as session:
        space, other = [
            (await execute(session, CreateSpace(name=name), actor=Actor.YOU)).value.id for name in ("Work", "Home")
        ]
        project = (
            await execute(session, CreateItem(space_id=space, title="Workshop", preset=Preset.PROJECT), actor=Actor.YOU)
        ).value.id
        inner = CreateItem(space_id=space, title="Its rooms", preset=Preset.PROJECT, parent_id=project)
        inner_id = (await execute(session, inner, actor=Actor.YOU)).value.id
        task = CreateItem(space_id=space, title="Book one", preset=Preset.TASK, parent_id=inner_id)
        task_id = (await execute(session, task, actor=Actor.YOU)).value.id
    targets = {
        "space": {"space_id": space},
        "project": {"project_id": project},
        "routine": {"routine": "models.prices"},
    }
    await desk.limit("0", **targets[on])
    held = Purpose(Role.CHAT, routine="models.prices") if on == "routine" else Purpose(Role.CHAT, item_id=task_id)

    with pytest.raises(OverLimitError) as refused:
        await _ask(desk, held)
    assert refused.value.limit.target.model_dump(exclude_none=True) == targets[on]
    desk.outside.answer = Reply(REPLY)
    assert await _ask(desk, Purpose(Role.CHAT, space_id=other)) == "Good morning"
    desk.outside.answer = Reply(REPLY)
    assert await _ask(desk, held, TURN) == "Good morning"


async def test_a_cut_reply_settles_what_arrived_and_frees_the_rest(desk: ModelDesk) -> None:
    desk.outside.answer = Reply([words("Good " * 6)], cut=True)

    with pytest.raises(AnswerCutError):
        await _ask(desk)

    (entry,) = await desk.entries()
    assert entry.estimated
    assert entry.written_tokens == 10  # 30 bytes
    assert entry.cost is not None
    assert Decimal(10) * Decimal("0.00002") < entry.cost < entry.reserved


async def test_a_call_stopped_midway_is_settled_too(desk: ModelDesk) -> None:
    reply = desk.outside.answer = Reply(REPLY, gate=asyncio.Event())
    started = asyncio.Event()

    async def ask() -> None:
        async with Agent(await desk.calls.model(desk.user, CHAT)).run_stream("Good?") as answer:
            async for _ in answer.stream_text(debounce_by=None):
                started.set()

    asking = asyncio.create_task(ask())
    async with asyncio.timeout(20):
        await started.wait()
        asking.cancel()
        await asyncio.wait([asking])
        await reply.closed.wait()

    (entry,) = await desk.entries()
    assert (entry.estimated, entry.written_tokens) == (True, 2)


@pytest.mark.parametrize(
    ("answer", "failure"),
    [
        (400, RequestRefusedError),
        (401, ModelKeyRefusedError),
        (402, NoCreditError),
        (404, ModelGoneError),
        (429, ModelsRestError),
        (503, ModelsRestError),
        (httpx2.ConnectError("no"), ModelsRestError),
    ],
)
async def test_a_call_that_failed_has_its_own_error_and_costs_nothing(
    desk: ModelDesk, answer: int | httpx2.HTTPError, failure: type[ModelCallError]
) -> None:
    desk.outside.answer = answer
    with pytest.raises(failure):
        await _ask(desk)
    assert [entry.cost for entry in await desk.entries()] == [0]


@pytest.mark.parametrize("lost", ["service", "secrets"])
async def test_a_call_that_may_have_arrived_counts_as_the_most_it_could_write(
    desk: ModelDesk, monkeypatch: pytest.MonkeyPatch, lost: str
) -> None:
    desk.outside.answer = httpx2.ReadTimeout("slow")
    if lost == "secrets":

        async def broken(*_: object) -> None:
            raise RuntimeError

        monkeypatch.setattr(Broker, "stream", broken)

    with pytest.raises(ModelsRestError if lost == "service" else VaultUnreachableError):
        await _ask(desk)

    (entry,) = await desk.entries()
    assert (entry.estimated, entry.written_tokens) == (True, 100)
    assert entry.cost is not None
    assert entry.cost > Decimal(100) * Decimal("0.00002")


async def test_a_whole_answer_that_was_cut_counts_as_the_most_it_could_write(desk: ModelDesk) -> None:
    desk.outside.answer = Reply([b'{"id": "gen-1", "choices": [{"message": {"content": "Good mor'], cut=True)

    with pytest.raises(AnswerCutError):
        await Agent(await desk.calls.model(desk.user, CHAT)).run("Good?")

    (entry,) = await desk.entries()
    assert (entry.estimated, entry.written_tokens) == (True, 100)


async def test_an_error_inside_a_reply_and_one_that_is_not_a_reply_have_theirs(desk: ModelDesk) -> None:
    desk.outside.answer = Reply([event(error={"code": 429, "message": "busy"}), b"data: [DONE]\n\n"])
    with pytest.raises(ModelsRestError):
        await _ask(desk)
    await desk.wake()
    desk.outside.answer = Reply([b"data: {}\n\n", b"data: [DONE]\n\n"])
    with pytest.raises(UnreadableAnswerError):
        await _ask(desk)


async def test_a_call_without_a_listed_model_or_a_key_says_so(desk: ModelDesk) -> None:
    await _list_only(desk, desk.outside.models[1])
    with pytest.raises(ModelGoneError):
        await _ask(desk)
    await desk.secrets.delete(desk.user, desk.key_id)
    with pytest.raises(NoModelKeyError):  # deleted a moment ago, which Jess hasn't recorded yet
        await _ask(desk, Purpose(Role.CLASSIFIER))
    async with desk.database.transaction(user_id=desk.user) as session:
        await record_secret_events(session, desk.secrets)
    with pytest.raises(NoModelKeyError):
        await desk.calls.model(desk.user, CHAT)
    assert desk.outside.calls == []


async def test_a_call_before_a_model_was_picked_says_so(desk: ModelDesk) -> None:
    async with desk.database.transaction(user_id=desk.user) as session:
        picked = (await read_activity(session, ActivityFilter(search="Picked"), before=None, limit=1)).entries[0]
        await undo(session, picked.id, actor=Actor.YOU)
    with pytest.raises(NoModelPickedError):
        await desk.calls.model(desk.user, CHAT)
