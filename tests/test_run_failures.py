"""The failure policy (tech §3.1): retries, one alert per problem, flags that stay, and runs skipped when nothing changed."""

import uuid
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.runs.policy import signature
from jess.commands.runs.registry import Need, Outcome, Routine, RunResult, Source, register_routine
from jess.commands.runs.starting import try_routine
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.conftest import ScratchDatabase


class State:
    """What the routine's script returns, needs and reads, new for each test."""

    def __init__(self) -> None:
        self.runs = 0
        self.outcome = Outcome(result=RunResult.SILENT, output="Checked")
        self.present = True
        self.marker: str | None = None


state = State()


async def check(session: AsyncSession) -> Outcome:  # noqa: ARG001
    state.runs += 1
    return state.outcome


async def key_present(session: AsyncSession) -> bool:  # noqa: ARG001
    return state.present


async def saved_state(session: AsyncSession) -> str | None:  # noqa: ARG001
    return state.marker


CHECK = register_routine(
    Routine(
        name="tests.failures.check",
        label="the invoice check",
        script=check,
        next_time=lambda after: after + timedelta(days=1),
        needs=(Need(what="the invoices key", present=key_present),),
        sources=(Source(name="condition", marker=saved_state),),
    )
)


@pytest.fixture(autouse=True)
def new_state() -> None:
    global state  # noqa: PLW0603 - the routine is registered once, the state is each test's own
    state = State()


def read(database: ScratchDatabase, query: str) -> list[tuple[Any, ...]]:
    with database.owner_connection() as connection:
        return connection.execute(query.encode()).fetchall()


def cards(database: ScratchDatabase) -> list[tuple[Any, ...]]:
    return read(
        database, "SELECT kind, matter_key, state, payload->>'title' FROM decisions ORDER BY created_at, matter_key"
    )


@pytest.fixture
async def on(settings: JessSettings, database: Database, user_id: UUID) -> None:
    """The routine, test-fired, so on with its wake tomorrow."""
    async with database.transaction(user_id=user_id) as session:
        await try_routine(session, CHECK.name)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    state.runs = 0


async def run_now(settings: JessSettings, database: ScratchDatabase, outcome: Outcome | None = None) -> None:
    """Make the wake due, and run it as the worker does."""
    state.outcome = outcome or state.outcome
    with database.owner_connection() as connection:
        connection.execute("UPDATE wakes SET due_at = now()")
    await run_worker(settings, wait=False, install_signal_handlers=False)


def failure(attempt: int) -> Outcome:
    """The same error, with what changes between tries."""
    return Outcome(
        result=RunResult.FAILED, output=f"Timeout after {attempt}.5 s at 12:0{attempt}, request {uuid.uuid4()}"
    )


def next_wake_after_run(database: ScratchDatabase) -> timedelta:
    (gap,) = read(database, "SELECT w.due_at - r.finished_at FROM wakes w, runs r ORDER BY r.started_at DESC LIMIT 1")[
        0
    ]
    return gap


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        ("Timeout after 30 s at 12:00:01", "Timeout after 5 s at 09:14:59", True),
        (
            "No row 204370c0-bf45-4923-8d56-573caeb2cf62 at 0x7f3a2b10",
            "No row b4cc4caf-98fe-4a2f-a894-b7034d216a6d at 0x7f99c0d0",
            True,
        ),
        ("Token 9f86d081884c7d65 expired", "Token 2c26b46b68ffc68f   expired", True),
        ("Timeout after 30 s", "Connection refused", False),
    ],
)
def test_a_signature_drops_what_changes_between_tries(first: str, second: str, *, same: bool) -> None:
    assert (signature(first) == signature(second)) is same


@pytest.mark.usefixtures("on")
async def test_a_routine_failing_ten_times_retries_with_backoff_and_raises_one_card(
    settings: JessSettings, migrated_database: ScratchDatabase
) -> None:
    gaps = []
    for attempt in range(10):
        await run_now(settings, migrated_database, failure(attempt))
        gaps.append(next_wake_after_run(migrated_database))

    minutes = [timedelta(minutes=m) for m in (0.5, 1, 5, 15, 60)]
    assert gaps == [*minutes, *[timedelta(days=1)] * 5]
    assert cards(migrated_database) == [
        (
            "runs.failed",
            f"runs.failed:{CHECK.name}:{signature(failure(0).output)}",
            "open",
            "The invoice check failed twice.",
        )
    ]


@pytest.mark.usefixtures("on")
async def test_a_failure_the_first_retry_fixes_raises_nothing(
    settings: JessSettings, migrated_database: ScratchDatabase
) -> None:
    await run_now(settings, migrated_database, failure(1))
    await run_now(settings, migrated_database, Outcome(result=RunResult.SILENT, output="Checked"))

    assert cards(migrated_database) == []
    assert next_wake_after_run(migrated_database) == timedelta(days=1)


@pytest.mark.usefixtures("on")
async def test_stop_reminding_me_silences_its_signature_until_another_fails_and_a_success_closes_it(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    for attempt in range(2):
        await run_now(settings, migrated_database, failure(attempt))
    (card_id, version) = read(migrated_database, "SELECT id, version FROM decisions")[0]
    async with database.transaction(user_id=user_id) as session:
        answer = AnswerDecision(decision_id=card_id, version=version, answer=ChooseAnswer(option="stop"))
        await execute(session, answer, actor=Actor.YOU)
    for attempt in range(2, 5):
        await run_now(settings, migrated_database, failure(attempt))
    silenced = cards(migrated_database)

    other = Outcome(result=RunResult.FAILED, output="Connection refused")
    for _ in range(2):
        await run_now(settings, migrated_database, other)
    raised_again = [card[1:3] for card in cards(migrated_database)]
    await run_now(settings, migrated_database, Outcome(result=RunResult.SILENT, output="Checked"))

    first_key = f"runs.failed:{CHECK.name}:{signature(failure(0).output)}"
    other_key = f"runs.failed:{CHECK.name}:{signature(other.output)}"
    assert [card[1:3] for card in silenced] == [(first_key, "answered")]
    assert raised_again == [(first_key, "answered"), (other_key, "open")]
    assert [card[1:3] for card in cards(migrated_database)] == [(first_key, "answered"), (other_key, "dismissed")]


@pytest.mark.usefixtures("on")
async def test_a_lasting_failure_is_reminded_once_a_day(
    settings: JessSettings, migrated_database: ScratchDatabase
) -> None:
    for attempt in range(2):
        await run_now(settings, migrated_database, failure(attempt))
    with migrated_database.owner_connection() as connection:
        connection.execute("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE task_name = 'runs.remind_failure'")
    await run_worker(settings, wait=False, install_signal_handlers=False)

    ((title, version),) = read(migrated_database, "SELECT payload->>'title', version FROM decisions")
    queued = read(
        migrated_database,
        "SELECT scheduled_at > now() + interval '23 hours' FROM procrastinate_jobs"
        " WHERE task_name = 'runs.remind_failure' AND status = 'todo'",
    )
    assert title.startswith("The invoice check has failed since ")
    assert version == 2
    assert queued == [(True,)]


@pytest.mark.usefixtures("on")
async def test_needs_you_stays_flagged_after_a_silent_run_until_progress(
    settings: JessSettings, migrated_database: ScratchDatabase
) -> None:
    states = []
    for result in (RunResult.NEEDS_YOU, RunResult.SILENT, RunResult.PROGRESS):
        await run_now(settings, migrated_database, Outcome(result=result, output=f"Approve invoice <b>{result}</b>"))
        states.append([card[2] for card in cards(migrated_database)])

    assert states == [["open"], ["open"], ["dismissed"]]
    assert cards(migrated_database)[0][:2] == ("runs.needs_you", f"runs.needs_you:{CHECK.name}")


@pytest.mark.usefixtures("on")
async def test_a_failed_preflight_blocks_the_routine_with_one_card_and_waits_for_its_next_time(
    settings: JessSettings, migrated_database: ScratchDatabase
) -> None:
    state.present = False
    for _ in range(2):
        await run_now(settings, migrated_database)

    statuses = read(migrated_database, "SELECT status, output FROM runs WHERE trigger = 'wake'")
    assert statuses == [("blocked", "Missing: the invoices key")] * 2
    assert state.runs == 0
    assert next_wake_after_run(migrated_database) == timedelta(days=1)
    assert cards(migrated_database) == [
        (
            "runs.blocked",
            f"runs.blocked:{CHECK.name}",
            "open",
            "I can't run the invoice check: the invoices key is missing.",
        )
    ]


async def test_a_routine_whose_markers_did_not_change_since_it_worked_is_skipped(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    state.marker = "seen 3 replies"
    async with database.transaction(user_id=user_id) as session:
        await try_routine(session, CHECK.name)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    await run_now(settings, migrated_database)
    state.marker = "seen 4 replies"
    await run_now(settings, migrated_database)
    state.marker = None
    await run_now(settings, migrated_database)
    await run_now(settings, migrated_database)

    statuses = read(migrated_database, "SELECT trigger, status FROM runs ORDER BY started_at, id")
    assert statuses == [
        ("test_fire", "finished"),
        ("wake", "skipped"),
        ("wake", "finished"),
        ("wake", "finished"),
        ("wake", "finished"),
    ]
    assert state.runs == 4


@pytest.mark.usefixtures("on")
async def test_try_it_now_runs_the_routine_and_a_new_failure_says_so(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    for attempt in range(2):
        await run_now(settings, migrated_database, failure(attempt))
    (card_id, version) = read(migrated_database, "SELECT id, version FROM decisions")[0]
    async with database.transaction(user_id=user_id) as session:
        answer = AnswerDecision(decision_id=card_id, version=version, answer=ChooseAnswer(option="try_now"))
        await execute(session, answer, actor=Actor.YOU)
    state.outcome = failure(2)
    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert state.runs == 3
    assert [card[2:] for card in cards(migrated_database)] == [
        ("answered", "The invoice check failed twice."),
        ("open", "The invoice check failed again."),
    ]
