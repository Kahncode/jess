"""What the Inbox shows beside the time engine's cards (features §9b), and the line each answer says (voice guide)."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.runs.missed import RunMissed
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.runs.routines import EXAMPLE, label
from jess.commands.runs.starting import try_routine
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.conftest import ScratchDatabase

outcome = [Outcome(result=RunResult.SILENT, output="Checked")]


async def check(session: AsyncSession) -> Outcome:  # noqa: ARG001
    return outcome[0]


CHECK = register_routine(
    Routine(
        name="tests.beside.check",
        label="the invoice check",
        script=check,
        next_time=lambda after: after + timedelta(days=1),
    )
)


async def inbox(api: AsyncClient) -> list[dict[str, Any]]:
    response = await api.get("/api/decisions")
    groups = response.json()
    return groups["today"] + groups["this_week"] + groups["no_rush"]


async def answer(database: Database, user_id: UUID, card: dict[str, Any], option: str) -> str:
    async with database.transaction(user_id=user_id) as session:
        command = AnswerDecision(decision_id=card["id"], version=card["version"], answer=ChooseAnswer(option=option))
        return (await execute(session, command, actor=Actor.YOU)).value.summary


async def test_a_failure_shows_since_when_how_often_its_next_try_and_why_and_stop_says_until_when(
    settings: JessSettings, migrated_database: ScratchDatabase, database: Database, user_id: UUID, api: AsyncClient
) -> None:
    async with database.transaction(user_id=user_id) as session:
        await try_routine(session, CHECK.name)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    outcome[0] = Outcome(result=RunResult.FAILED, output='mail folder "Invoices" not found')
    for _ in range(2):
        with migrated_database.owner_connection() as connection:
            connection.execute("UPDATE wakes SET due_at = now()")
        await run_worker(settings, wait=False, install_signal_handlers=False)
    with migrated_database.owner_connection() as connection:
        ((first, last, next_at),) = connection.execute(
            "SELECT min(r.started_at), max(r.started_at), max(w.due_at) FROM runs r, wakes w WHERE r.result = 'failed'"
        ).fetchall()

    (card,) = await inbox(api)
    beside = card["beside"]

    assert (beside["kind"], beside["tries"], beside["work"]) == ("failure", 2, 'mail folder "Invoices" not found')
    assert [datetime.fromisoformat(beside[key]) for key in ("since", "last_at", "next_at")] == [first, last, next_at]
    stop = "I won't remind you about this until it works, or fails another way."
    assert await answer(database, user_id, card, "stop") == stop


async def test_a_missed_card_shows_what_was_missed_and_skip_says_when_it_runs_again(
    database: Database, user_id: UUID, api: AsyncClient
) -> None:
    async with database.transaction(user_id=user_id) as session:
        await RunMissed.example(session)

    (card,) = await inbox(api)

    assert card["payload"]["title"].startswith("Missed while I was offline: ")
    assert [thing["name"] for thing in card["beside"]["things"]] == [label(EXAMPLE.name)]
    assert card["beside"]["late_reminders"] == []
    assert await answer(database, user_id, card, "skip") == "Skipped. It runs again at its next time."
