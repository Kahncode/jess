"""
One turn of a chat (tech §1.8, §1.16, §4.1): it reads what you wrote, answers as it goes, and leaves its reply.

It streams through its run's events, which any client can replay. Before each request to the model it reads what you
wrote since (D102). When it asks you something it waits, holding no transaction and no worker. You typed what it
answers, so no spending limit stops it, and it says when you are over (D99): the one place that says so.

Whoever locks both takes the chat's row before the run's.
"""

import asyncio
import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, override
from uuid import UUID

from pydantic_ai.messages import ModelMessage, ModelRequest, UserContent, UserPromptPart
from pydantic_ai.models import Model
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.history import stored
from jess.agents.loop import AgentLoop, Waiting, Watcher
from jess.ai.client import ModelCalls
from jess.ai.failures import InvalidOutputError, ModelCallError
from jess.ai.typed import TypedTurn
from jess.assistant import assistant_name
from jess.chat.compaction import compact, to_leave_out, turns_said
from jess.chat.context import (
    core_facts_changed,
    core_facts_now,
    items_now,
    page_now,
    said_so_far,
    stable_part,
    true_now,
)
from jess.chat.pictures import Unread, can_see
from jess.chat.scripts_asked import NO_ANSWER, go_on_with_scripts, kept
from jess.chat.store import Ending, add_reply, lock_chat, open_turn, read_unread, touch
from jess.commands.brain.files import BrainUnavailableError
from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.decisions.views import DecisionState, get_decision
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.events import EventKind, add_event
from jess.commands.runs.leases import HeldRun, finish_in
from jess.commands.runs.questions import answered, drop_questions, use_answer
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.chat_models import Chat
from jess.db.fencing import check_fence
from jess.db.model_models import ModelPrice
from jess.db.plain import plain
from jess.db.time_models import Run
from jess.outside.gate import Gate
from jess.outside.markers import unmarked
from shared.core.logging import get_logger

# Words are written together when they come faster than this
_FLUSH_SECONDS = 0.1
# How long a turn waits for your answer before it looks by itself: it is woken at once otherwise
_LOOK_SECONDS = 15
_UNREAD = "I couldn't check some text from outside for orders to me, so I didn't read it. I'll try again next time."
_UNSEARCHED = "I couldn't search what I know in the Brain, so something may be missing here."


@dataclass
class Turn(Watcher):
    held: HeldRun
    chat_id: UUID
    # Set when your answer came
    woken: asyncio.Event
    data: Path | None
    clock: Callable[[], datetime]
    # Its model takes pictures
    _sees: bool = field(default=True, init=False)
    # The reply that stands, and the text being written after it
    _kept: str = field(default="", init=False)
    _writing: str = field(default="", init=False)
    _unsent: str = field(default="", init=False)
    _sent_at: float = field(default=0, init=False)
    _gate: Gate = field(init=False)
    # What this turn exchanged
    _new: list[ModelMessage] = field(default_factory=list, init=False)

    async def run(self) -> UUID | None:
        """The next turn, when you wrote something this one didn't read. It isn't started."""
        ended: Ending = "answer"
        reason = None
        try:
            await self._answer()
        except ModelCallError as error:
            ended, reason = "failed", {"code": error.code, "words": str(error)}
            if isinstance(error, InvalidOutputError):
                await self.took_back()
        return await self._close(ended, reason)

    async def fail(self) -> UUID | None:
        """End it after an error nobody expected."""
        return await self._close(
            "failed", {"code": "failed", "words": "I hit a bug of mine. Its details are in my log"}
        )

    async def _answer(self) -> None:
        chat, model, context_tokens = await self._model()
        gate = self._gate = Gate(self.held, partial(self._call, Role.CLASSIFIER))
        await self._compact(chat, model, context_tokens, gate)
        items = await items_now(self.held.work(), gate, chat.id)
        page = await page_now(self.held.work(), gate, chat.page)
        async with self._transaction() as session:
            chat = await lock_chat(session, self.chat_id)
            unread = await read_unread(session, chat.id, self.held.id)
            if not unread:
                return  # taken back before it was read
            core_facts = await core_facts_now(session, self.held.id)
            stable = await stable_part(session, chat, self.data, core_facts)
            history = await said_so_far(session, chat, sees=self._sees)
            now = await true_now(session, chat, [items, *page], history, self.clock())
            now += core_facts_changed(stable, core_facts, history)
            await touch(session, chat.id)
            prompt = [*now, *self._read(unread)]
            await self._keep(session, [ModelRequest(parts=[UserPromptPart(content=prompt)])])
        loop = AgentLoop(self.held, model, stable, str, watcher=self, clock=self.clock, gate=gate)
        ended = await loop.run(prompt, history)
        while isinstance(ended, Waiting):
            ended = await loop.go_on(ended, await self._wait(ended), loop.messages)
        for missed, words in ((self.held.unchecked, _UNREAD), (self.held.unsearched, _UNSEARCHED)):
            if missed:
                # Said by code: the model may not
                await self.said(words)
                await self.wrote()

    async def _model(self) -> tuple[Chat, Model, int | None]:
        async with self._transaction() as session:
            chat = await lock_chat(session, self.chat_id)
            name = chat.model or await model_for(session, Role.CHAT)
            self._sees = await can_see(session, name)
            known = select(ModelPrice.context_tokens).where(ModelPrice.model == name)
            context_tokens = (await session.execute(known)).scalar_one_or_none()
        return chat, await self._call(Role.CHAT, chat.model), context_tokens

    async def _call(self, role: Role, name: str | None = None) -> Model:
        user_id = self.held.record.user_id
        assert user_id is not None  # noqa: S101 - a chat is someone's
        calls = ModelCalls(self.held.record.database, self.held.client)
        purpose = Purpose(role, item_id=self.held.item_id, run_id=self.held.id)
        return await calls.model(user_id, purpose, turn=TypedTurn(), name=name)

    async def _compact(self, chat: Chat, model: Model, context_tokens: int | None, gate: Gate) -> None:
        async with self._transaction() as session:
            left_out = to_leave_out(await turns_said(session, chat.id), context_tokens)
            name = await assistant_name(session, self.data)
        if not left_out:
            return
        # With the cheap model, or the chat's own when that one can't: its context surely holds it
        for each in (await self._call(Role.SUMMARIES), model):
            try:
                await compact(self.held, each, chat, left_out, name=name, gate=gate)
            except ModelCallError as error:
                get_logger().warning("A chat could not be compacted", chat=str(chat.id), error=error.code)
            except BrainUnavailableError as error:
                # Its facts have nowhere to go: it goes on whole
                get_logger().warning("A chat could not be compacted", chat=str(chat.id), error=error.code)
                return
            else:
                return

    async def _wait(self, asked: Waiting) -> dict[str, Any]:
        """Your answer, once you gave one: from then on it can't be taken back."""
        async with self._transaction() as session:
            await touch(session, self.chat_id)
            await self._note(session, "question", {"decision_id": str(asked.decision_id)})
            # Cut here, the next turn goes on with the script that asked
            await self._keep(session, self._new, kept(asked))
        while True:
            self.woken.clear()
            async with self._transaction() as session:
                await check_fence(session)
            async with self.held.record.transaction() as session:
                card = await get_decision(session, asked.decision_id, lock=True)
                if (answer := answered(card)) is not None:
                    await use_answer(session, asked.decision_id, self.held.id)
                    return answer.content
                closed = card.state != DecisionState.OPEN
            if closed:
                async with self._transaction() as session:
                    await self._keep(session, self._new)
                return NO_ANSWER
            with suppress(TimeoutError):
                await asyncio.wait_for(self.woken.wait(), _LOOK_SECONDS)

    @override
    async def before_request(self) -> Sequence[UserContent]:
        async with self._transaction() as session:
            await lock_chat(session, self.chat_id)
            unread = await read_unread(session, self.chat_id, self.held.id)
            if unread:
                await self._note(session, "read", {"message_ids": [str(each.id) for each in unread]})
                await self._keep(session, [*self._new, *self._written(unread)])
                await touch(session, self.chat_id)
        read = self._read(unread)
        if gave := await go_on_with_scripts(self.held, self.clock, self._gate, self._wait):
            async with self._transaction() as session:
                await self._keep(session, [*self._new, ModelRequest(parts=[UserPromptPart(content=gave)])])
        return [*read, *gave]

    @override
    async def said(self, words: str) -> None:
        if not self._writing and self._kept:
            words = f"\n\n{words}"
        self._writing += words
        self._unsent += words
        if time.monotonic() - self._sent_at >= _FLUSH_SECONDS:
            await self._send()

    @override
    async def wrote(self) -> None:
        await self._send()
        self._kept, self._writing = self._kept + self._writing, ""

    @override
    async def took_back(self) -> None:
        self._writing = self._unsent = ""
        async with self._transaction() as session:
            await self._note(session, "restart", {"text": plain(self._kept)})

    @override
    async def step(self, messages: list[ModelMessage]) -> None:
        async with self._transaction() as session:
            await self._keep(session, messages)

    async def _keep(
        self, session: AsyncSession, exchanged: list[ModelMessage], waiting: dict[str, Any] | None = None
    ) -> None:
        """What it exchanged so far, for the next one, whatever ends this one. `waiting`: the script that asked."""
        await check_fence(session, hold=True)
        self._new = exchanged
        state = {"history": stored(exchanged), **(waiting or {})}
        await session.execute(update(Run).where(Run.id == self.held.id).values(state=state))

    async def _send(self) -> None:
        if not self._unsent:
            return
        async with self._transaction() as session:
            await self._note(session, "tokens", {"text": plain(self._unsent)})
        self._unsent, self._sent_at = "", time.monotonic()

    def _transaction(self) -> Any:  # noqa: ANN401 - a transaction of the run, which runs no command
        return self.held.work().transaction()

    async def _note(self, session: AsyncSession, kind: EventKind, data: dict[str, Any]) -> None:
        # The run's row first, as Stop takes them
        await check_fence(session, hold=True)
        await add_event(session, self.held.id, kind, data)

    async def _close(self, ended: Ending, reason: dict[str, Any] | None) -> UUID | None:
        if ended == "failed":
            self._kept += self._writing
        await self._send()
        text = unmarked(plain(self._kept)).strip()
        result = RunResult.FAILED if ended == "failed" else RunResult.DELIVER
        said = f"Stopped: {reason['words']}" if reason else "Answered"
        async with self.held.record.transaction() as session:
            await lock_chat(session, self.chat_id)
            if ended == "failed" and not self._new:
                # It failed before it read anything: what you wrote is its own, or the next turn would fail the same
                self._new = self._written(await read_unread(session, self.chat_id, self.held.id))
            await finish_in(session, self.held, Outcome(result=result, output=said))
            await drop_questions(session, run_id=self.held.id)
            if self._new or text or reason:
                over = await self._over(session)
                steps = stored(self._new)
                await add_reply(
                    session,
                    self.chat_id,
                    self.held.id,
                    ended=ended,
                    text=text,
                    steps=steps,
                    reason=reason,
                    over_limit=over,
                )
            return await open_turn(session, await lock_chat(session, self.chat_id))

    async def _over(self, session: AsyncSession) -> dict[str, Any] | None:
        purpose = Purpose(Role.CHAT, item_id=self.held.item_id, run_id=self.held.id)
        if (reached := await limit_reached(session, purpose)) is None:
            return None
        limit, used = reached
        return {"target": limit.target.model_dump(mode="json"), "amount": str(limit.amount), "used": str(used)}

    def _read(self, unread: Sequence[Unread]) -> list[UserContent]:
        return [part for each in unread for part in each.content(sees=self._sees)]

    def _written(self, unread: Sequence[Unread]) -> list[ModelMessage]:
        return [ModelRequest(parts=[UserPromptPart(content=self._read(unread))])] if unread else []
