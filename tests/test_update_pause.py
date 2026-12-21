"""The update pause (tech §1.10, D40): drain, interrupt, read-only and resume, through the admin API."""

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Request
from procrastinate import JobContext
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api.admin import create_admin_app
from jess.api.dependencies import Session
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from jess.db.user import create_user
from jess.jobs import defer, job
from jess.jobs.queue import DATABASE_CONTEXT_KEY
from jess.settings import AdminSettings, JessSettings
from jess.worker.main import run_worker
from tests.conftest import ADDRESS, ScratchDatabase, signed_in_token, write_headers

TOKEN = "updater token, not a real one"  # noqa: S105
AUTHORIZED = {"Authorization": f"Bearer {TOKEN}"}
WAIT_SECONDS = 10
# Every route of the admin API: each needs the token, and none is on the app's port
ADMIN_ROUTES = [
    ("POST", "/admin/drain"),
    ("GET", "/admin/drain-status"),
    ("POST", "/admin/interrupt"),
    ("POST", "/admin/read-only"),
    ("POST", "/admin/resume"),
    ("GET", "/admin/updates/mode"),
    ("POST", "/admin/updates/offers"),
    ("GET", f"/admin/updates/offers/0.2.0?image=ghcr.io/kahncode/jess@sha256:{'2' * 64}"),
    ("POST", "/admin/updates/results"),
]


class Gate:
    """What the test's jobs report and wait on, new for each test."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.runs = 0


gate = Gate()


@job(name="tests.pause.note")
async def note(session: AsyncSession, body: str) -> None:
    gate.runs += 1
    await session.execute(text("INSERT INTO notes (body) VALUES (:body)"), {"body": body})


@job(name="tests.pause.note_when_released")
async def note_when_released(session: AsyncSession, body: str) -> None:
    await session.execute(text("INSERT INTO notes (body) VALUES (:body)"), {"body": body})
    gate.started.set()
    await gate.release.wait()


@pytest.fixture(autouse=True)
def new_gate() -> None:
    global gate  # noqa: PLW0603 - the jobs are declared once, the gate is each test's own
    gate = Gate()


@pytest.fixture
def paused_settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    """One job at a time, and the updater's token in a file."""
    with migrated_database.owner_connection() as connection:
        connection.execute("CREATE TABLE notes (body text NOT NULL)")
    token_file = tmp_path / "secrets ü" / "updater_token"
    token_file.parent.mkdir()
    token_file.write_text(f"{TOKEN}\n", encoding="utf-8")
    settings = migrated_database.settings()
    return settings.model_copy(
        update={
            "worker": settings.worker.model_copy(update={"concurrency": 1}),
            "admin": AdminSettings(port=0, token_file=token_file),
        }
    )


def client(app: FastAPI, token: str | None = None) -> AsyncClient:
    """A client of the app; with a session's token, signed in, each write with its CSRF header and idempotency key."""
    if token is None:
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    async def add_key(request: Request) -> None:
        request.headers.update(write_headers())

    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url=ADDRESS,
        cookies={SESSION_COOKIE: token},
        event_hooks={"request": [add_key]},
    )


@pytest.fixture
async def token(paused_settings: JessSettings) -> str:
    """A sign-in session of the instance's user, made before any pause."""
    database = Database(paused_settings.database)
    async with database.transaction() as session:
        await create_user(session)
        token = await signed_in_token(session)
    await database.close()
    return token


def app_with_notes(settings: JessSettings) -> FastAPI:
    """The app, with two routes it doesn't have: any new route is under the pause without code of its own."""
    app = create_app(settings)

    @app.post("/api/notes")
    async def add_note(session: Session, body: str) -> None:
        await session.execute(text("INSERT INTO notes (body) VALUES (:body)"), {"body": body})

    @app.get("/api/notes")
    async def list_notes(session: Session) -> list[str]:
        return list((await session.execute(text("SELECT body FROM notes ORDER BY body"))).scalars())

    return app


@pytest.fixture
async def admin(paused_settings: JessSettings) -> AsyncIterator[AsyncClient]:
    database = Database(paused_settings.database)
    async with client(create_admin_app(paused_settings, database)) as admin:
        admin.headers.update(AUTHORIZED)
        yield admin
    await database.close()


def read(database: ScratchDatabase, query: str) -> list[tuple[Any, ...]]:
    with database.owner_connection() as connection:
        return connection.execute(query.encode()).fetchall()


def job_statuses(database: ScratchDatabase) -> list[tuple[str, str]]:
    return cast(
        "list[tuple[str, str]]", read(database, "SELECT task_name, status::text FROM procrastinate_jobs ORDER BY id")
    )


async def queue(settings: JessSettings, task: Any, body: str) -> None:  # noqa: ANN401
    database = Database(settings.database)
    async with database.transaction() as session:
        await defer(session, task, body=body)
    await database.close()


@pytest.mark.parametrize(
    ("token_file_content", "headers"),
    [
        (None, AUTHORIZED),  # no token configured: even the right one is refused
        ("", {"Authorization": "Bearer "}),
        (TOKEN, {}),
        (TOKEN, {"Authorization": "Bearer not the token"}),
        (TOKEN, {"Authorization": f"Basic {TOKEN}"}),
    ],
)
async def test_admin_refuses_requests_without_the_updater_token(
    paused_settings: JessSettings, tmp_path: Path, token_file_content: str | None, headers: dict[str, str]
) -> None:
    token_file = tmp_path / "token"
    if token_file_content is not None:
        token_file.write_text(token_file_content, encoding="utf-8")
    settings = paused_settings.model_copy(update={"admin": AdminSettings(token_file=token_file)})
    database = Database(settings.database)
    async with client(create_admin_app(settings, database)) as admin:
        for method, path in ADMIN_ROUTES:
            assert (await admin.request(method, path, headers=headers)).status_code == 401, path
    await database.close()


async def test_the_admin_api_has_its_own_port(paused_settings: JessSettings) -> None:
    app = create_app(paused_settings)
    async with app.router.lifespan_context(app), client(app) as app_client:
        host, port = app.state.admin_address
        async with AsyncClient(base_url=f"http://{host}:{port}", headers=AUTHORIZED) as admin:
            assert (await admin.get("/admin/drain-status")).json()["pause"] == "none"
        for method, path in ADMIN_ROUTES:
            assert (await app_client.request(method, path, headers=AUTHORIZED)).status_code == 404, path


async def test_drain_is_harmless_twice_and_never_loosens_read_only(admin: AsyncClient) -> None:
    states = [(await admin.post(path)).json()["pause"] for path in ["/admin/drain", "/admin/drain"]]
    states += [(await admin.post(path)).json()["pause"] for path in ["/admin/read-only", "/admin/drain"]]
    assert states == ["draining", "draining", "read_only", "read_only"]


async def wait_for(event: asyncio.Event) -> None:
    async with asyncio.timeout(WAIT_SECONDS):
        await event.wait()


async def test_draining_lets_the_running_job_finish_and_starts_no_other(
    paused_settings: JessSettings, migrated_database: ScratchDatabase, admin: AsyncClient, token: str
) -> None:
    await queue(paused_settings, note_when_released, "running")
    await queue(paused_settings, note, "queued")
    # One job at a time: the worker fetches the next one once the first ends, and stops when it finds none
    worker = asyncio.create_task(run_worker(paused_settings, wait=False, install_signal_handlers=False))
    await wait_for(gate.started)

    status = (await admin.post("/admin/drain")).json()
    gate.release.set()
    async with asyncio.timeout(WAIT_SECONDS):
        await worker
    async with client(app_with_notes(paused_settings), token) as app:
        assert (await app.post("/api/notes", params={"body": "from a request"})).status_code == 200

    assert (status["pause"], status["running_jobs"]) == ("draining", 1)
    assert job_statuses(migrated_database) == [
        ("tests.pause.note_when_released", "succeeded"),
        ("tests.pause.note", "todo"),
    ]
    assert read(migrated_database, "SELECT body FROM notes ORDER BY body") == [("from a request",), ("running",)]


async def test_read_only_refuses_the_writes_of_any_route_or_job(
    paused_settings: JessSettings, migrated_database: ScratchDatabase, admin: AsyncClient, token: str
) -> None:
    await admin.post("/admin/read-only")
    database = Database(paused_settings.database)
    context = cast("JobContext", type("Context", (), {"additional_context": {DATABASE_CONTEXT_KEY: database}}))
    run_note = cast("Callable[..., Any]", note)

    async with client(app_with_notes(paused_settings), token) as app:
        read_answer = await app.get("/api/notes")
        write_answer = await app.post("/api/notes", params={"body": "from a request"})
    # A job runs as the worker runs it: in the transaction `job` gives it
    with pytest.raises(JessIsUpdatingError):
        await run_note(context, body="from a job")
    await database.close()

    assert read_answer.status_code == 200
    assert (write_answer.status_code, write_answer.json()["error"]) == (503, "updating")
    assert read(migrated_database, "SELECT body FROM notes") == []


async def test_the_pause_survives_restarts_until_the_updater_lifts_it(
    paused_settings: JessSettings, migrated_database: ScratchDatabase, admin: AsyncClient, token: str
) -> None:
    await queue(paused_settings, note, "queued")
    await admin.post("/admin/read-only")

    # Each a new process's view: a new app, a new worker
    async with client(app_with_notes(paused_settings), token) as app:
        assert (await app.post("/api/notes", params={"body": "refused"})).status_code == 503
    await run_worker(paused_settings, wait=False, install_signal_handlers=False)
    assert job_statuses(migrated_database) == [("tests.pause.note", "todo")]

    assert (await admin.post("/admin/resume")).json()["pause"] == "none"
    await run_worker(paused_settings, wait=False, install_signal_handlers=False)
    await run_worker(paused_settings, wait=False, install_signal_handlers=False)
    async with client(app_with_notes(paused_settings), token) as app:
        assert (await app.post("/api/notes", params={"body": "after"})).status_code == 200

    assert gate.runs == 1
    assert job_statuses(migrated_database) == [("tests.pause.note", "succeeded")]


async def test_an_interrupted_job_rolls_back_and_never_runs_again(
    paused_settings: JessSettings, migrated_database: ScratchDatabase, admin: AsyncClient
) -> None:
    await queue(paused_settings, note_when_released, "interrupted")
    worker = asyncio.create_task(run_worker(paused_settings, wait=False, install_signal_handlers=False))
    await wait_for(gate.started)

    await admin.post("/admin/drain")
    interrupted = (await admin.post("/admin/interrupt")).json()
    async with asyncio.timeout(WAIT_SECONDS):
        await worker
    await admin.post("/admin/resume")
    await run_worker(paused_settings, wait=False, install_signal_handlers=False)

    assert interrupted == {"interrupted_jobs": 1}
    assert job_statuses(migrated_database) == [("tests.pause.note_when_released", "aborted")]
    assert read(migrated_database, "SELECT body FROM notes") == []
