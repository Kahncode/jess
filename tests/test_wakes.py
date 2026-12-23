"""The time engine (tech §3.1): wakes claimed once and on time, routines on only once tried, runs with typed results."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api.admin import create_admin_app
from jess.commands import Actor, execute
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.runs.routines import RoutineNotTestedError, TurnOnRoutine
from jess.commands.runs.starting import Restart, claim_due_wakes, try_routine
from jess.db.database import Database
from jess.db.pause import PauseState, set_pause
from jess.db.user import set_user
from jess.settings import AdminSettings, JessSettings, WorkerSettings
from jess.worker.main import run_worker
from jess.worker.wakes import MAX_SLEEP_SECONDS, claim_pass
from tests.conftest import ScratchDatabase

WAIT_SECONDS = 10
TOKEN = "updater token, not a real one"  # noqa: S105
NOON = datetime(2027, 1, 4, 12, 0, tzinfo=UTC)
# A worker up for long: nothing it claims is a catch-up
UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))


class Gate:
    """What the test's scripts report and wait on, new for each test."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.hold = False
        self.runs = 0
        self.outcome = Outcome(result=RunResult.SILENT, output="Noted")


gate = Gate()


async def note(session: AsyncSession) -> Outcome:  # noqa: ARG001
    gate.runs += 1
    gate.started.set()
    if gate.hold:
        await gate.release.wait()
    return gate.outcome


async def breaks(session: AsyncSession) -> Outcome:
    await session.execute(text("INSERT INTO notes (body) VALUES ('rolled back')"))
    msg = "the script broke"
    raise RuntimeError(msg)


def next_day(after: datetime) -> datetime:
    return after + timedelta(days=1)


NOTE = register_routine(Routine(name="tests.wakes.note", label="the note", script=note, next_time=next_day))
BREAKS = register_routine(
    Routine(name="tests.wakes.breaks", label="the breaking check", script=breaks, next_time=next_day)
)
UNTRIED = register_routine(
    Routine(name="tests.wakes.untried", label="the untried note", script=note, next_time=next_day)
)


@pytest.fixture(autouse=True)
def new_gate() -> None:
    global gate  # noqa: PLW0603 - the routines are registered once, the gate is each test's own
    gate = Gate()


@pytest.fixture
def worker_settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    with migrated_database.owner_connection() as connection:
        connection.execute("CREATE TABLE notes (body text NOT NULL)")
    token_file = tmp_path / "secrets ü" / "updater_token"
    token_file.parent.mkdir()
    token_file.write_text(TOKEN, encoding="utf-8")
    return migrated_database.settings().model_copy(update={"admin": AdminSettings(port=0, token_file=token_file)})


def read(database: ScratchDatabase, query: str) -> list[tuple[Any, ...]]:
    with database.owner_connection() as connection:
        return connection.execute(query.encode()).fetchall()


def runs(database: ScratchDatabase) -> list[tuple[Any, ...]]:
    return read(database, "SELECT routine, trigger, status, result, output FROM runs ORDER BY started_at, id")


def make_due(database: ScratchDatabase, at: datetime | None = None) -> None:
    with database.owner_connection() as connection:
        connection.execute("UPDATE wakes SET due_at = coalesce(%s, now())", (at,))


async def tried(settings: JessSettings, database: Database, user_id: UUID, name: str = NOTE.name) -> None:
    """Test-fire the routine, and run its run as the worker does."""
    async with database.transaction(user_id=user_id) as session:
        await try_routine(session, name)
    await run_worker(settings, wait=False, install_signal_handlers=False)


@pytest.fixture
async def on(worker_settings: JessSettings, database: Database, user_id: UUID) -> None:
    """The routine `NOTE`, test-fired, so on with its wake tomorrow; the gate starts again."""
    await tried(worker_settings, database, user_id)
    gate.runs = 0
    gate.started.clear()


@pytest.fixture
async def admin(worker_settings: JessSettings, database: Database) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=create_admin_app(worker_settings, database))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        client.headers["Authorization"] = f"Bearer {TOKEN}"
        yield client


async def test_a_test_fire_records_its_run_and_turns_the_routine_on(
    worker_settings: JessSettings,
    migrated_database: ScratchDatabase,
    database: Database,
    user_id: UUID,
    api: AsyncClient,
) -> None:
    before = datetime.now(UTC)
    await tried(worker_settings, database, user_id)

    routines = {routine["name"]: routine for routine in (await api.get("/api/routines")).json()}
    assert runs(migrated_database) == [(NOTE.name, "test_fire", "finished", "silent", "Noted")]
    (due_at,) = read(migrated_database, "SELECT due_at FROM wakes")[0]
    assert before + timedelta(days=1) <= due_at <= datetime.now(UTC) + timedelta(days=1)
    note_view = routines[NOTE.name]
    assert (note_view["on"], note_view["next_at"] is not None) == (True, True)
    assert [(run["trigger"], run["result"]) for run in note_view["runs"]] == [("test_fire", "silent")]
    assert (routines[UNTRIED.name]["on"], routines[UNTRIED.name]["runs"]) == (False, [])


async def test_a_routine_never_test_fired_does_not_run(
    worker_settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    # A test-fire that fails leaves it off
    await tried(worker_settings, database, user_id, BREAKS.name)
    (failed_run,) = read(migrated_database, "SELECT id FROM runs")[0]
    await run_worker(worker_settings, wait=False, install_signal_handlers=False)

    async with database.transaction(user_id=user_id) as session:
        for name, run_id in [(UNTRIED.name, failed_run), (BREAKS.name, failed_run)]:
            with pytest.raises(RoutineNotTestedError):
                await execute(session, TurnOnRoutine(name=name, run_id=run_id), actor=Actor.YOU)

    assert read(migrated_database, "SELECT count(*) FROM routines UNION ALL SELECT count(*) FROM wakes") == [(0,), (0,)]
    assert [run[:4] for run in runs(migrated_database)] == [(BREAKS.name, "test_fire", "finished", "failed")]
    assert gate.runs == 0


@pytest.mark.parametrize("result", list(RunResult))
async def test_every_run_records_its_one_result_and_its_output(
    worker_settings: JessSettings,
    migrated_database: ScratchDatabase,
    database: Database,
    user_id: UUID,
    result: RunResult,
) -> None:
    gate.outcome = Outcome(result=result, output=f"Output of {result}")
    await tried(worker_settings, database, user_id)
    assert runs(migrated_database) == [(NOTE.name, "test_fire", "finished", result.value, f"Output of {result}")]


async def test_a_script_that_raises_fails_with_its_error_and_leaves_no_write(
    worker_settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    await tried(worker_settings, database, user_id, BREAKS.name)
    assert runs(migrated_database) == [
        (BREAKS.name, "test_fire", "finished", "failed", "RuntimeError: the script broke")
    ]
    assert read(migrated_database, "SELECT body FROM notes") == []


@pytest.mark.usefixtures("on")
async def test_a_wake_runs_at_its_time_and_not_before(migrated_database: ScratchDatabase, database: Database) -> None:
    make_due(migrated_database, NOON + timedelta(minutes=10))

    sleeps = [
        await claim_pass(database, NOON, UP),
        await claim_pass(database, NOON + timedelta(minutes=9, seconds=59), UP),
    ]
    claimed_before = read(migrated_database, "SELECT count(*) FROM runs WHERE trigger = 'wake'")
    await claim_pass(database, NOON + timedelta(minutes=10), UP)

    assert sleeps == [MAX_SLEEP_SECONDS, 1.0]
    assert claimed_before == [(0,)]
    assert [run[:3] for run in runs(migrated_database)][1:] == [(NOTE.name, "wake", "running")]


@pytest.mark.usefixtures("on")
async def test_writing_a_due_wake_wakes_the_sleeping_loop(
    worker_settings: JessSettings, migrated_database: ScratchDatabase
) -> None:
    listener = await psycopg.AsyncConnection.connect(
        migrated_database.owner_url.set(drivername="postgresql").render_as_string(hide_password=False), autocommit=True
    )
    await listener.execute("LISTEN jess_wakes")
    worker = asyncio.create_task(run_worker(worker_settings, install_signal_handlers=False))
    try:
        # Once its run moved the wake on to tomorrow, the worker is up and its loop asleep
        make_due(migrated_database)
        async for _ in listener.notifies(timeout=WAIT_SECONDS):
            if gate.started.is_set() and read(migrated_database, "SELECT run_id FROM wakes") == [(None,)]:
                break
        gate.started.clear()

        # Asleep for MAX_SLEEP_SECONDS, the loop runs the new wake within WAIT_SECONDS only if the notification woke it
        make_due(migrated_database)
        async with asyncio.timeout(WAIT_SECONDS):
            await gate.started.wait()
    finally:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker
        await listener.close()


@pytest.mark.usefixtures("on")
async def test_two_workers_claim_a_due_wake_once(
    worker_settings: JessSettings, migrated_database: ScratchDatabase, user_id: UUID
) -> None:
    make_due(migrated_database)
    first, second = Database(worker_settings.database), Database(worker_settings.database)
    claims = []
    async with first.transaction() as one:
        await set_user(one, user_id)
        claims.append(await claim_due_wakes(one, datetime.now(UTC), UP))
        async with second.transaction() as other:  # while the first claim is under way
            await set_user(other, user_id)
            claims.append(await claim_due_wakes(other, datetime.now(UTC), UP))
    async with second.transaction() as other:  # once it committed
        await set_user(other, user_id)
        claims.append(await claim_due_wakes(other, datetime.now(UTC), UP))
    await first.close()
    await second.close()
    await run_worker(worker_settings, wait=False, install_signal_handlers=False)

    assert claims == [1, 0, 0]
    assert gate.runs == 1


@pytest.mark.usefixtures("on")
@pytest.mark.parametrize("pause", [PauseState.DRAINING, PauseState.READ_ONLY])
async def test_no_wake_is_claimed_during_the_pause_and_it_runs_once_lifted(
    worker_settings: JessSettings, migrated_database: ScratchDatabase, database: Database, pause: PauseState
) -> None:
    make_due(migrated_database)
    async with database.transaction(ignore_pause=True) as session:
        await set_pause(session, pause)
    await run_worker(worker_settings, wait=False, install_signal_handlers=False)
    claimed_while_paused = read(migrated_database, "SELECT count(*) FROM runs WHERE trigger = 'wake'")

    async with database.transaction(ignore_pause=True) as session:
        await set_pause(session, PauseState.NONE)
    await run_worker(worker_settings, wait=False, install_signal_handlers=False)

    assert claimed_while_paused == [(0,)]
    assert gate.runs == 1


@pytest.mark.usefixtures("on")
async def test_an_interrupted_run_leaves_its_wake_due_again(
    worker_settings: JessSettings, migrated_database: ScratchDatabase, admin: AsyncClient
) -> None:
    gate.hold = True
    make_due(migrated_database)
    worker = asyncio.create_task(run_worker(worker_settings, wait=False, install_signal_handlers=False))
    async with asyncio.timeout(WAIT_SECONDS):
        await gate.started.wait()

    await admin.post("/admin/drain")
    assert (await admin.post("/admin/interrupt")).json() == {"interrupted_jobs": 1}
    async with asyncio.timeout(WAIT_SECONDS):
        await worker
    await admin.post("/admin/resume")
    gate.release.set()
    await run_worker(worker_settings, wait=False, install_signal_handlers=False)

    assert [run[1:4] for run in runs(migrated_database)] == [
        ("test_fire", "finished", "silent"),
        ("wake", "interrupted", None),
        ("wake", "finished", "silent"),
    ]
    assert gate.runs == 2
