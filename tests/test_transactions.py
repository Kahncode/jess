"""One transaction per request or job: an error leaves none of its writes and none of the jobs it queued."""

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api.dependencies import Session
from jess.api.main import create_app
from jess.db.database import Database
from jess.jobs import defer, job
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.conftest import ScratchDatabase


class RefusedError(Exception):
    pass


@job(name="tests.write_note")
async def write_note(session: AsyncSession, body: str) -> None:
    await session.execute(text("INSERT INTO notes (body) VALUES (:body)"), {"body": body})


@job(name="tests.write_note_then_fail")
async def write_note_then_fail(session: AsyncSession, body: str) -> None:
    await session.execute(text("INSERT INTO notes (body) VALUES (:body)"), {"body": body})
    await defer(session, write_note, body=f"{body}, follow-up")
    raise RefusedError


@pytest.fixture
def notes(migrated_database: ScratchDatabase) -> ScratchDatabase:
    """A table for the tests to write, created by the owner like every table: the app account can write its rows."""
    with migrated_database.owner_connection() as connection:
        connection.execute("CREATE TABLE notes (body text NOT NULL)")
    return migrated_database


def read(database: ScratchDatabase) -> tuple[list[str], list[tuple[str, str]]]:
    """The notes, and the queued jobs with their status, as another connection sees them."""
    with database.owner_connection() as connection:
        bodies = [body for (body,) in connection.execute("SELECT body FROM notes ORDER BY body")]
        jobs = connection.execute("SELECT task_name, status::text FROM procrastinate_jobs ORDER BY id").fetchall()
    return bodies, jobs


@pytest.fixture
async def client(notes: ScratchDatabase, settings: JessSettings) -> AsyncIterator[AsyncClient]:  # noqa: ARG001
    app: FastAPI = create_app(settings)

    @app.post("/notes")
    async def add_note(session: Session, body: str, *, fail: bool) -> None:
        await session.execute(text("INSERT INTO notes (body) VALUES (:body)"), {"body": body})
        await defer(session, write_note, body=f"{body}, from a job")
        if fail:
            raise RefusedError

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    await app.state.database.close()


@pytest.mark.parametrize("fail", [False, True])
async def test_a_request_commits_all_or_nothing(client: AsyncClient, notes: ScratchDatabase, *, fail: bool) -> None:
    response = await client.post("/notes", params={"body": "hello", "fail": fail})

    assert response.status_code == (500 if fail else 200)
    expected = ([], []) if fail else (["hello"], [("tests.write_note", "todo")])
    assert read(notes) == expected


async def test_a_job_queued_in_a_transaction_runs_after_the_commit(
    notes: ScratchDatabase, database: Database, settings: JessSettings
) -> None:
    async with database.transaction() as session:
        await defer(session, write_note, body="from a job")
        assert read(notes) == ([], [])

    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert read(notes) == (["from a job"], [("tests.write_note", "succeeded")])


async def test_a_failed_job_leaves_no_writes_and_no_queued_job(
    notes: ScratchDatabase, database: Database, settings: JessSettings
) -> None:
    async with database.transaction() as session:
        await defer(session, write_note_then_fail, body="doomed")

    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert read(notes) == ([], [("tests.write_note_then_fail", "failed")])
