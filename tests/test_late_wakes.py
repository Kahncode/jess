"""Late wakes (tech §3.4, §3.1): once Jess is back, a late wake runs once, late, or joins the one missed card."""

from datetime import UTC, datetime, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.expiry import ExpireDecision
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.runs.late import LateLimit, latest_time
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.runs.routines import SetLateLimit
from jess.commands.runs.starting import Restart, try_routine
from jess.db.database import Database
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from jess.worker.wakes import MAX_SLEEP_SECONDS, claim_pass
from tests.conftest import ScratchDatabase

PARIS = ZoneInfo("Europe/Paris")


async def note(session: AsyncSession) -> Outcome:  # noqa: ARG001
    return Outcome(result=RunResult.SILENT, output="Noted")


def hourly(after: datetime) -> datetime:
    return after + timedelta(hours=1)


def daily(after: datetime) -> datetime:
    return after + timedelta(days=1)


def routine(name: str, next_time: Any, **declared: Any) -> Routine:  # noqa: ANN401 - the routine's fields
    return register_routine(
        Routine(name=f"tests.late.{name}", label=f"the {name}", script=note, next_time=next_time, **declared)
    )


HOURLY = routine("hourly", hourly)
DAILY = routine("daily", daily)
WITHIN_HOUR = LateLimit(within=timedelta(hours=1))
BRIEFS = [routine(f"brief_{n}", daily, late_limit=WITHIN_HOUR) for n in ("a", "b", "c")]
CATCH_UPS = [routine(f"catch_up_{n}", hourly) for n in range(4)]
THINKS = routine("thinks", daily, calls_model=True)


def read(database: ScratchDatabase, query: str, *args: Any) -> list[tuple[Any, ...]]:  # noqa: ANN401
    with database.owner_connection() as connection:
        return connection.execute(query.encode(), args).fetchall()


def wake_runs(database: ScratchDatabase) -> list[tuple[Any, ...]]:
    return read(database, "SELECT routine, status, late_for FROM runs WHERE trigger = 'wake' ORDER BY started_at, id")


def cards(database: ScratchDatabase) -> list[tuple[Any, ...]]:
    return read(database, "SELECT id, state, version, payload->>'title', expires_at FROM decisions ORDER BY created_at")


def make_due(database: ScratchDatabase, routines: list[Routine], at: datetime) -> None:
    with database.owner_connection() as connection:
        for each in routines:
            connection.execute(
                "UPDATE wakes SET due_at = %s FROM routines r WHERE r.id = wakes.routine_id AND r.name = %s",
                (at, each.name),
            )


def next_at(database: ScratchDatabase, each: Routine) -> datetime:
    query = "SELECT w.due_at FROM wakes w JOIN routines r ON r.id = w.routine_id WHERE r.name = %s"
    return read(database, query, each.name)[0][0]


async def turn_on(settings: JessSettings, database: Database, user_id: UUID, routines: list[Routine]) -> None:
    async with database.transaction(user_id=user_id) as session:
        for each in routines:
            await try_routine(session, each.name)
    await run_worker(settings, wait=False, install_signal_handlers=False)


def restarted(at: datetime, worker: WorkerSettings | None = None) -> Restart:
    return Restart.of(worker or WorkerSettings(), up_since=at)


async def test_a_wake_late_for_several_of_its_times_runs_once_for_the_last(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    await turn_on(settings, database, user_id, [HOURLY])
    now = datetime.now(UTC)
    make_due(migrated_database, [HOURLY], now - timedelta(hours=3, minutes=10))  # 3 hours offline

    await claim_pass(database, now, restarted(now))
    await claim_pass(database, now, restarted(now))
    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert wake_runs(migrated_database) == [(HOURLY.name, "finished", now - timedelta(minutes=10))]
    assert cards(migrated_database) == []
    assert next_at(migrated_database, HOURLY) > now


async def test_past_its_late_limit_a_wake_is_missed_once_and_runs_only_when_asked(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    await turn_on(settings, database, user_id, [DAILY])
    async with database.transaction(user_id=user_id) as session:
        await execute(session, SetLateLimit(name=DAILY.name, late_limit=60), actor=Actor.YOU)
    now = datetime.now(UTC)
    make_due(migrated_database, [DAILY], now - timedelta(hours=3))

    await claim_pass(database, now, restarted(now))
    await claim_pass(database, now, restarted(now))
    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert wake_runs(migrated_database) == [(DAILY.name, "missed", now - timedelta(hours=3))]
    ((card_id, state, version, title, expires_at),) = cards(migrated_database)
    assert (state, title.startswith("Missed while I was offline: the daily at ")) == ("open", True)
    # It expires when the routine comes due again: a run now would mean nothing then
    assert expires_at == next_at(migrated_database, DAILY) > now

    async with database.transaction(user_id=user_id) as session:
        answer = AnswerDecision(decision_id=card_id, version=version, answer=ChooseAnswer(option="run_now"))
        await execute(session, answer, actor=Actor.YOU)
    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert [run[:2] for run in wake_runs(migrated_database)] == [(DAILY.name, "missed"), (DAILY.name, "finished")]


async def test_what_one_outage_misses_is_one_card_that_expires_to_skip(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    await turn_on(settings, database, user_id, BRIEFS)
    now = datetime.now(UTC)
    make_due(migrated_database, BRIEFS[:1], now - timedelta(hours=3))
    await claim_pass(database, now, restarted(now))
    make_due(migrated_database, BRIEFS[1:], now - timedelta(hours=2))
    await claim_pass(database, now, restarted(now))

    ((card_id, state, version, title, _),) = cards(migrated_database)
    assert (state, version, title.startswith("Missed 3 things while I was offline, from ")) == ("open", 2, True)
    with migrated_database.owner_connection() as connection:  # its expiry comes
        connection.execute("ALTER TABLE decisions DISABLE TRIGGER USER")
        connection.execute("UPDATE decisions SET expires_at = now() - interval '1 second'")
        connection.execute("ALTER TABLE decisions ENABLE TRIGGER USER")
    async with database.transaction(user_id=user_id) as session:
        await execute(session, ExpireDecision(decision_id=card_id), actor=Actor.SYSTEM)
    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert [card[1] for card in cards(migrated_database)] == ["expired"]
    assert sorted(run[:2] for run in wake_runs(migrated_database)) == [(each.name, "missed") for each in BRIEFS]
    assert all(next_at(migrated_database, each) > now for each in BRIEFS)


async def test_after_a_restart_only_so_many_catch_ups_run_at_once(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    worker = WorkerSettings(catch_ups_at_once=2)
    settings = settings.model_copy(update={"worker": worker})
    await turn_on(settings, database, user_id, CATCH_UPS)
    now = datetime.now(UTC)
    make_due(migrated_database, CATCH_UPS, now - timedelta(hours=3))
    running = "SELECT count(*) FROM runs WHERE status = 'running'"

    await claim_pass(database, now, restarted(now, worker))
    await claim_pass(database, now, restarted(now, worker))
    at_first = read(migrated_database, running)
    await run_worker(settings, wait=False, install_signal_handlers=False)  # those two end; it starts no other
    after_two = read(migrated_database, running)
    await claim_pass(database, now, restarted(now, worker))

    assert (at_first, after_two, read(migrated_database, running)) == ([(2,)], [(0,)], [(2,)])


async def test_after_a_restart_wakes_that_call_a_model_wait_a_while(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID
) -> None:
    await turn_on(settings, database, user_id, [THINKS])
    up = datetime.now(UTC)
    make_due(migrated_database, [THINKS], up)

    asleep = await claim_pass(database, up + timedelta(seconds=30), restarted(up))
    held = wake_runs(migrated_database)
    await claim_pass(database, up + timedelta(seconds=120), restarted(up))

    assert (asleep, held) == (MAX_SLEEP_SECONDS, [])
    assert wake_runs(migrated_database) == [(THINKS.name, "running", None)]


@pytest.mark.parametrize(
    ("limit", "due", "deadline"),
    [
        (LateLimit(), datetime(2027, 1, 4, 6, tzinfo=UTC), None),
        (
            LateLimit(within=timedelta(hours=2)),
            datetime(2027, 1, 4, 6, tzinfo=UTC),
            datetime(2027, 1, 4, 8, tzinfo=UTC),
        ),
        # The morning brief, until noon in Paris; due after noon, until noon the next day
        (LateLimit(until=time(12)), datetime(2027, 1, 4, 6, tzinfo=UTC), datetime(2027, 1, 4, 11, tzinfo=UTC)),
        (LateLimit(until=time(12)), datetime(2027, 1, 4, 11, 30, tzinfo=UTC), datetime(2027, 1, 5, 11, tzinfo=UTC)),
        # Summer time: noon in Paris is 10:00 UTC
        (LateLimit(until=time(12)), datetime(2027, 7, 5, 5, tzinfo=UTC), datetime(2027, 7, 5, 10, tzinfo=UTC)),
    ],
    ids=["always", "within", "until", "until-tomorrow", "until-summer"],
)
def test_a_late_limit_ends_at_its_deadline(limit: LateLimit, due: datetime, deadline: datetime | None) -> None:
    assert limit.deadline(due, PARIS) == deadline


@pytest.mark.parametrize(
    ("due", "latest"),
    [
        (datetime(2027, 1, 4, 9, 30, tzinfo=UTC), datetime(2027, 1, 4, 11, 30, tzinfo=UTC)),
        (datetime(2027, 1, 4, 11, tzinfo=UTC), datetime(2027, 1, 4, 12, tzinfo=UTC)),  # its next time is now
        (datetime(2027, 1, 4, 11, 59, tzinfo=UTC), datetime(2027, 1, 4, 11, 59, tzinfo=UTC)),
    ],
)
def test_a_late_wake_runs_for_the_latest_of_its_times(due: datetime, latest: datetime) -> None:
    assert latest_time(hourly, due, datetime(2027, 1, 4, 12, tzinfo=UTC)) == latest
