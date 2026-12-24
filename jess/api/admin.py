"""
The admin API, for the host updater alone: it pauses Jess for an update and lifts the pause (tech §1.10, D40).

Its routes for updates that ask first are in `jess.api.admin_updates`.

It is its own app on its own port (`admin.port`), served beside the app by the API process, so the tailnet proxy, which
reaches only the app's port, never exposes it. Every request needs the updater's token (`admin.token_file`) as a bearer
token; without a configured token, every request is refused.

- `POST /admin/drain`: the worker starts no job; running ones finish, queued ones wait, requests still write.
- `GET /admin/drain-status`: the pause, and how many jobs are running.
- `POST /admin/interrupt`: cancel the jobs still running once the updater's timeout passed. Each rolls back and ends
  interrupted (procrastinate's `aborted`), never run again by itself.
- `POST /admin/read-only`: also refuse every write, from a request or a job.
- `POST /admin/resume`: lift the pause, after a healthy update, a rollback or an update given up on.

Each is harmless to repeat, and only `resume` loosens the pause: Jess never lifts it on its own, at startup neither.
"""

import asyncio
import contextlib
import hashlib
import hmac
from collections.abc import AsyncIterator, Generator
from datetime import datetime
from http import HTTPStatus
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api.admin_updates import going_back_router, restore_tests_router
from jess.api.admin_updates import router as updates_router
from jess.api.errors import command_refused
from jess.commands import CommandError
from jess.db.database import Database
from jess.db.pause import PauseState, interrupt_running_jobs, read_pause, running_jobs, set_pause
from jess.settings import JessSettings
from shared.core.catch_exception_middleware import CatchExceptionMiddleware
from shared.core.logging import RequestIDLoggerMiddleware, get_logger
from shared.core.request_context import RequestContextMiddleware

_bearer = HTTPBearer(auto_error=False)


async def _require_updater_token(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> None:
    expected: bytes | None = request.app.state.updater_token_digest
    presented = hashlib.sha256(credentials.credentials.encode() if credentials else b"").digest()
    # Digests of equal length, compared in constant time: neither the token's content nor its length leaks
    if expected is None or not hmac.compare_digest(presented, expected):
        raise HTTPException(
            HTTPStatus.UNAUTHORIZED, "The updater's token is required", headers={"WWW-Authenticate": "Bearer"}
        )


async def _admin_transaction(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    # The admin API's own state is the pause itself: it must be readable and writable while Jess is paused
    async with database.transaction(ignore_pause=True) as session:
        yield session


AdminSession = Annotated[AsyncSession, Depends(_admin_transaction, scope="function")]
router = APIRouter(prefix="/admin", tags=["admin"])


class DrainStatus(BaseModel):
    pause: PauseState
    changed_at: datetime
    running_jobs: int


class Interrupted(BaseModel):
    interrupted_jobs: int


async def _status(session: AsyncSession) -> DrainStatus:
    pause, changed_at = await read_pause(session)
    return DrainStatus(pause=pause, changed_at=changed_at, running_jobs=await running_jobs(session))


@router.post("/drain")
async def drain(session: AdminSession) -> DrainStatus:
    await set_pause(session, PauseState.DRAINING, only_tighten=True)
    return await _status(session)


@router.get("/drain-status")
async def drain_status(session: AdminSession) -> DrainStatus:
    return await _status(session)


@router.post("/interrupt", responses={HTTPStatus.CONFLICT: {"description": "Jess is not paused"}})
async def interrupt(session: AdminSession) -> Interrupted:
    pause, _ = await read_pause(session)
    if pause is PauseState.NONE:
        # Unpaused, the worker would start the next jobs at once: there is nothing to wait for
        raise HTTPException(HTTPStatus.CONFLICT, "Jobs are interrupted only while Jess is paused: drain first")
    return Interrupted(interrupted_jobs=await interrupt_running_jobs(session))


@router.post("/read-only")
async def read_only(session: AdminSession) -> DrainStatus:
    await set_pause(session, PauseState.READ_ONLY)
    return await _status(session)


@router.post("/resume")
async def resume(session: AdminSession) -> DrainStatus:
    await set_pause(session, PauseState.NONE)
    get_logger().info("The updater lifted the pause")
    return await _status(session)


def _token_digest(path: Path | None) -> bytes | None:
    """The token's SHA-256, or None when no token is configured: then every request is refused."""
    try:
        token = path.read_text(encoding="utf-8").strip() if path else ""
    except OSError as error:
        get_logger().warning(
            "The updater's token can't be read: the admin API refuses every request", error=repr(error)
        )
        return None
    if not token:
        get_logger().warning("No updater token is configured: the admin API refuses every request")
        return None
    return hashlib.sha256(token.encode()).digest()


def create_admin_app(settings: JessSettings, database: Database) -> FastAPI:
    app = FastAPI(
        title=f"{settings.app_name} admin",
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(_require_updater_token)],
    )
    app.state.database = database
    app.state.updater_token_digest = _token_digest(settings.admin.token_file)
    app.add_middleware(CatchExceptionMiddleware, show_errors=settings.is_dev_environment())
    app.add_middleware(RequestIDLoggerMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(CommandError, command_refused)
    app.include_router(router)
    app.include_router(updates_router)
    app.include_router(going_back_router)
    app.include_router(restore_tests_router)
    return app


class _AdminServer(uvicorn.Server):
    """uvicorn's server, which leaves the stop signals to the app's: the app's lifespan stops this one."""

    def __init__(self, config: uvicorn.Config) -> None:
        super().__init__(config)
        self.ready = asyncio.Event()

    @contextlib.contextmanager
    def capture_signals(self) -> Generator[None]:
        yield

    async def startup(self, sockets: list | None = None) -> None:  # pyright: ignore[reportMissingTypeArgument]
        await super().startup(sockets)
        self.ready.set()


async def _serve(server: _AdminServer) -> None:
    try:
        await server.serve()
    except SystemExit as error:  # uvicorn exits when it can't listen, such as on a port already taken
        msg = "The admin API could not start"
        raise RuntimeError(msg) from error


@contextlib.asynccontextmanager
async def serve_admin_api(settings: JessSettings, database: Database) -> AsyncIterator[tuple[str, int]]:
    """Serve the admin API until the block ends, and give the address it listens on. Raise if it can't listen."""
    app = create_admin_app(settings, database)
    config = uvicorn.Config(app, host=settings.admin.host, port=settings.admin.port, lifespan="off", log_config=None)
    server = _AdminServer(config)
    serving = asyncio.create_task(_serve(server))
    ready = asyncio.create_task(server.ready.wait())
    await asyncio.wait({serving, ready}, return_when=asyncio.FIRST_COMPLETED)
    if not server.ready.is_set():
        ready.cancel()
        await serving  # raises why it stopped
        msg = "The admin API stopped before it started"
        raise RuntimeError(msg)
    try:
        host, port = server.servers[0].sockets[0].getsockname()[:2]
        yield host, port
    finally:
        server.should_exit = True
        await serving
