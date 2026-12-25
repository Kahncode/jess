"""The queue of the agent runs (tech §1.8): the most pressing first, only so many at once, and one Stop took never runs."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.runs.stopping import stop_run
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.db.time_models import Run
from jess.jobs import defer, job
from jess.settings import JessSettings, SecretsSettings
from jess.worker.main import run_worker
from tests.agent_run import Trigger


class State:
    """What ran, new for each test."""

    def __init__(self) -> None:
        self.order: list[UUID] = []
        self.running = self.most = 0
        # Set by the job beside the agent runs; None: they don't wait for it
        self.beside: asyncio.Event | None = None


state = State()


@agent_job(name="tests.agent")
async def work_on(held: HeldRun) -> Outcome:
    state.order.append(held.id)
    state.running += 1
    state.most = max(state.most, state.running)
    if state.beside is not None:
        await asyncio.wait_for(state.beside.wait(), 20)
    state.running -= 1
    return Outcome(result=RunResult.SILENT, output="Done")


@job(name="tests.beside_agents")
async def beside(session: AsyncSession) -> None:  # noqa: ARG001
    assert state.beside is not None
    state.beside.set()


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(f"{__name__}.state", State())


async def queue(database: Database, user_id: UUID, *triggers: Trigger) -> list[UUID]:
    async with database.transaction(user_id=user_id) as session:
        new = [
            NewRun(RunKind.AGENT, trigger, routine="tests.agent" if trigger == "test_fire" else None)
            for trigger in triggers
        ]
        return [await queue_run(session, work_on, each) for each in new]


async def statuses(database: Database, user_id: UUID) -> dict[UUID, str]:
    async with database.transaction(user_id=user_id) as session:
        return dict((await session.execute(select(Run.id, Run.status))).tuples().all())


def worker(settings: JessSettings, **limits: int) -> JessSettings:
    return settings.model_copy(update={"worker": settings.worker.model_copy(update=limits)})


async def test_a_chat_starts_before_a_routine_and_a_routine_before_the_background(
    settings: JessSettings, database: Database, user_id: UUID
) -> None:
    background, routine, chat = await queue(database, user_id, "background", "test_fire", "chat")

    await run_worker(worker(settings, concurrency=1), wait=False, install_signal_handlers=False)

    assert state.order == [chat, routine, background]
    assert set((await statuses(database, user_id)).values()) == {"finished"}


async def test_other_jobs_go_on_while_agent_runs_wait_for_room(
    settings: JessSettings, database: Database, user_id: UUID
) -> None:
    state.beside = asyncio.Event()
    await queue(database, user_id, "chat", "chat")
    async with database.transaction(user_id=user_id) as session:
        await defer(session, beside)

    await run_worker(worker(settings, concurrency=4, agent_runs_at_once=1), wait=False, install_signal_handlers=False)

    assert (state.beside.is_set(), state.most) == (True, 1)


async def test_a_run_stopped_in_the_queue_never_starts(
    settings: JessSettings, database: Database, user_id: UUID
) -> None:
    stopped, other = await queue(database, user_id, "chat", "background")
    async with database.transaction(user_id=user_id) as session:
        # No vault to tell: the run is stopped all the same
        await stop_run(session, SecretsClient(SecretsSettings()), stopped)

    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert state.order == [other]
    assert await statuses(database, user_id) == {stopped: "stopped", other: "finished"}
