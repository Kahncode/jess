"""
The lease of a model's or an agent's run (tech §1.5): taken when it starts, renewed while it works, given up at its end.

- `open_run` records a run, not started yet: `queue_run` (`jess.commands.runs.agents`) queues its job, or a chat's turn
  starts it at once.
- `hold` takes the lease, renews it beside the work, and gives a `HeldRun`: the transactions and the calls to `secrets`
  that carry its token. When a renewal finds the run stopped, what it still does is refused.
- `finish` records how it ended.

A run whose process is gone stops renewing: its lease expires, and the worker's loop marks it interrupted.
"""

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.events import add_event
from jess.commands.runs.of_agents import agent_of_run
from jess.commands.runs.on_a_website import OnAWebsite
from jess.commands.runs.on_the_web import OnTheWeb
from jess.commands.runs.one_service import OneService
from jess.commands.runs.parking import RESTS_UNTIL
from jess.commands.runs.policy import signature
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.secrets.client import SecretsClient
from jess.db.agent import OfAgent
from jess.db.fencing import Fence, RunStoppedError
from jess.db.time_models import OUTPUT_LENGTH, Run
from jess.db.user import require_user
from jess.jobs import Work
from jess.outside.markers import new_mark
from shared.core.logging import get_logger
from shared.forward_contract import RunLease

# How long a run may be silent before what it does is refused, and how often it says it is there
LEASE = timedelta(minutes=2)
RENEW_EVERY = timedelta(seconds=30)
# What a sub-run may never do, whatever its grant and its tools say (tech §1.4): ask you, or cause an effect outside Jess
NEVER_IN_A_SUB_RUN = frozenset({"decisions.raise", "decisions.raise_approval", "effects.request"})


class RunKind(StrEnum):
    """Stored: never rename one."""

    SCRIPT = "script"
    # One call of a model, with no tools
    MODEL = "model"
    AGENT = "agent"


@dataclass(frozen=True)
class NewRun:
    kind: Literal[RunKind.MODEL, RunKind.AGENT]
    trigger: Literal["wake", "test_fire", "chat", "background", "routine_part", "part_try", "run", "answer"]
    # The tools it may use, by name (`jess.tools.grants`): none for a model call
    grants: Iterable[str] = ()
    routine: str | None = None
    wake_id: UUID | None = None
    # The run that starts it, whose change set it writes to
    parent_run_id: UUID | None = None
    item_id: UUID | None = None
    chat_id: UUID | None = None
    # The chat that handed it its work, which it reports to
    works_for_id: UUID | None = None
    # What it goes on writing to, with what it already changed. None: its parent's, or one of its own
    change_set_id: UUID | None = None
    # The run your answer goes on from, and where it was (`jess.commands.runs.parking`)
    resumes_run_id: UUID | None = None
    state: dict[str, Any] | None = None
    # The agent of yours that asked for it, with its key. None: its parent's, or nobody but you or Jess
    agent_key_id: UUID | None = None
    # What it starts with holds words someone else may have written
    tainted: bool = False


async def open_run(
    session: AsyncSession, new: NewRun, *, run_id: UUID | None = None, job_id: int | None = None
) -> UUID:
    """Record a run that is about to start, or whose job is queued."""
    run_id, change_set_id, agent_key_id = run_id or uuid.uuid7(), new.change_set_id, new.agent_key_id
    if new.parent_run_id is not None:
        query = select(Run.change_set_id, Run.agent_key_id).where(Run.id == new.parent_run_id)
        change_set_id, agent_key_id = (await session.execute(query)).one()
    values = {
        "id": run_id,
        "user_id": await require_user(session),
        "kind": new.kind,
        "trigger": new.trigger,
        "routine": new.routine,
        "wake_id": new.wake_id,
        "parent_run_id": new.parent_run_id,
        "item_id": new.item_id,
        "chat_id": new.chat_id,
        "works_for_id": new.works_for_id,
        "agent_key_id": agent_key_id,
        "resumes_run_id": new.resumes_run_id,
        "state": new.state,
        "tainted": new.tainted,
        "change_set_id": change_set_id or uuid.uuid7(),
        "grants": sorted(new.grants) if new.kind is RunKind.AGENT else [],
        "job_id": job_id,
        "status": "running",
    }
    await session.execute(insert(Run).values(**values))
    return run_id


@dataclass
class HeldRun:
    """A run at work. Everything it does goes through `work` and `client`, which carry its lease."""

    id: UUID
    kind: RunKind
    grants: frozenset[str]
    item_id: UUID | None
    fence: Fence
    expires_at: datetime
    _outside: Work
    _client: SecretsClient
    routine: str | None = None
    chat_id: UUID | None = None  # The chat it is a turn of
    works_for_id: UUID | None = None  # The one that handed it its work
    # Another run started it: it never asks you anything (tech §1.4)
    is_sub_run: bool = False
    # You wait for it: a chat's turn, or a run it started. The sandbox takes it first
    for_chat: bool = False
    # Of a researcher (`jess.agents.researcher`): what it was given and read. No other run opens a page
    web: OnTheWeb | None = None
    # Of the one that does what you approved on a website (`jess.agents.website_doer`): no other has a browser
    website: OnAWebsite | None = None
    # Of one that looks for something in one connected service (`jess.commands.after_meetings`): it gets no other's tools
    service: OneService | None = None
    # Of a run that goes on from your answer
    state: dict[str, Any] | None = None
    # The id of the marks around someone else's words in what its models read (`jess.outside`)
    mark: str = field(default_factory=new_mark)
    # The tools of your services it found by a search, by name
    found: set[str] = field(default_factory=set)
    # Its checks of such words take turns, and whether some couldn't be checked, so weren't read
    checking: asyncio.Lock = field(default_factory=asyncio.Lock)
    unchecked: bool = False
    # Its programs that reach a service take turns: each has a way out of its own, in the place of the one before
    going_out: asyncio.Lock = field(default_factory=asyncio.Lock)
    # Its scripts that may ask you something take turns, and whether one waits for your answer: one question at a time
    asking: asyncio.Lock = field(default_factory=asyncio.Lock)
    asked: bool = False
    # The brain could not be searched or read
    unsearched: bool = False
    # Of what it read of the web: the hashes of texts that seem to give orders, which no card asks about, and the
    # addresses whose words were kept from its models
    giving_orders: set[str] = field(default_factory=set)
    kept_out: set[str] = field(default_factory=set)
    # The web could not be searched
    unsearched_web: bool = False

    @property
    def of_agent(self) -> OfAgent | None:
        return self._outside.of_agent

    @property
    def about_chat_id(self) -> UUID | None:
        """The chat whose items, files and words of yours it is about, a turn of it or not."""
        return self.chat_id or self.works_for_id

    def work(self, commands: frozenset[str] = frozenset()) -> Work:
        """Its transactions, for these commands alone: none unless they are named."""
        if self.is_sub_run:
            commands -= NEVER_IN_A_SUB_RUN
        return replace(self._outside, fence=replace(self.fence, commands=commands), through=self.client)

    @property
    def record(self) -> Work:
        """What Jess notes about the run, also once it was stopped: never what the run itself writes."""
        return self._outside

    @property
    def client(self) -> SecretsClient:
        return self._client.for_run(self.lease)

    def lease(self) -> RunLease:
        return RunLease(run=self.id, token=self.fence.token, expires_at=self.expires_at)


async def _take(outside: Work, client: SecretsClient, run_id: UUID) -> HeldRun:
    """Only once: a run that was started already, or stopped before it was, is refused."""
    taken = (
        update(Run)
        .where(Run.id == run_id, Run.status == "running", Run.kind != RunKind.SCRIPT, Run.lease_expires_at.is_(None))
        .values(lease_expires_at=func.clock_timestamp() + LEASE, fence_token=Run.fence_token + 1)
        .returning(Run)
    )
    async with outside.transaction() as session:
        if (run := (await session.execute(taken)).scalar_one_or_none()) is None:
            raise RunStoppedError
        await add_event(session, run_id, "status", {"status": "running"})
        outside = replace(outside, of_agent=await agent_of_run(session, run), through=client)
    assert run.lease_expires_at is not None  # noqa: S101 - just written
    fence = Fence(run.id, run.fence_token, run.change_set_id, frozenset())
    grants = frozenset(run.grants)
    more = {"routine": run.routine, "chat_id": run.chat_id, "works_for_id": run.works_for_id, "state": run.state}
    more |= {"is_sub_run": run.parent_run_id is not None, "for_chat": run.chat_id is not None}
    return HeldRun(run.id, RunKind(run.kind), grants, run.item_id, fence, run.lease_expires_at, outside, client, **more)


async def renew(held: HeldRun) -> None:
    """Raise `RunStoppedError` once it was stopped, or expired: an expired lease never comes back."""
    current = update(Run).where(
        Run.id == held.id,
        Run.status == "running",
        Run.fence_token == held.fence.token,
        Run.lease_expires_at > func.clock_timestamp(),
    )
    renewed = current.values(lease_expires_at=func.clock_timestamp() + LEASE).returning(Run.lease_expires_at)
    async with held.record.transaction() as session:
        expires_at = (await session.execute(renewed)).scalar_one_or_none()
    if expires_at is None:
        raise RunStoppedError
    held.expires_at = expires_at


async def _keep(held: HeldRun, every: timedelta) -> None:
    while True:
        await asyncio.sleep(every.total_seconds())
        try:
            await renew(held)
        except RunStoppedError:
            return
        except Exception as error:  # noqa: BLE001 - the lease outlasts a few failed tries, and expires past them
            get_logger().warning("A run's lease could not be renewed", run=str(held.id), error=repr(error))


# What a run left open that must close with it, whatever ended it
AT_ITS_END: list[Callable[[UUID], Awaitable[None]]] = []


@asynccontextmanager
async def hold(outside: Work, client: SecretsClient, run_id: UUID) -> AsyncIterator[HeldRun]:
    """Take the run's lease and keep it for the block. Raises `RunStoppedError` when it isn't there to take."""
    held = await _take(outside, client, run_id)
    keeper = asyncio.create_task(_keep(held, RENEW_EVERY))
    try:
        yield held
    finally:
        for close in AT_ITS_END:
            await close(run_id)
        keeper.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await keeper


async def finish(held: HeldRun, outcome: Outcome, state: dict[str, Any] | None = None) -> None:
    """
    Record how the run ended, once. Raises `RunStoppedError` when it was stopped, or expired, before.

    `state`: where it was, for the run that your answer starts.
    """
    async with held.record.transaction() as session:
        await finish_in(session, held, outcome, state)


async def finish_in(
    session: AsyncSession, held: HeldRun, outcome: Outcome, state: dict[str, Any] | None = None
) -> None:
    """The same, in a transaction with what else its end writes."""
    failed = outcome.result is RunResult.FAILED
    ended = (
        update(Run)
        .where(Run.id == held.id, Run.status == "running", Run.fence_token == held.fence.token)
        .where(Run.lease_expires_at > func.clock_timestamp())
        .values(
            status="finished",
            result=outcome.result.value,
            output=outcome.output[:OUTPUT_LENGTH],
            signature=signature(outcome.output) if failed else None,
            finished_at=func.now(),
            state=state,
        )
        .returning(Run.id)
    )
    if (await session.execute(ended)).first() is None:
        raise RunStoppedError
    await add_event(session, held.id, "status", {"status": "finished", "result": outcome.result.value})
    if failed:
        from jess.commands.skills.fixing import after_failed_run  # noqa: PLC0415 - it queues runs

        await after_failed_run(session, held.id)
    from jess.commands.looking_back.quiet import after_run  # noqa: PLC0415 - so does it

    if RESTS_UNTIL not in (state or {}):  # it isn't over: its models rest
        await after_run(session, held, outcome.result)
