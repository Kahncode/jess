"""
The admin API, for the host updater alone: it pauses Jess for an update and lifts the pause (tech §1.10, D40).

Its routes for updates that ask first, and for what the host tools found, are in `jess.api.admin_updates`.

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

import contextlib
from collections.abc import AsyncIterator
from datetime import datetime
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api.admin_updates import going_back_router, restore_tests_router, self_check_router
from jess.api.admin_updates import router as updates_router
from jess.api.beside import require_token, serve_beside, token_digest
from jess.api.errors import command_refused
from jess.commands import CommandError
from jess.db.database import Database
from jess.db.pause import PauseState, interrupt_running_jobs, read_pause, running_jobs, set_pause
from jess.settings import JessSettings
from shared.core.catch_exception_middleware import CatchExceptionMiddleware
from shared.core.logging import RequestIDLoggerMiddleware, get_logger
from shared.core.request_context import RequestContextMiddleware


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


def create_admin_app(settings: JessSettings, database: Database) -> FastAPI:
    app = FastAPI(
        title=f"{settings.app_name} admin",
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_token(token_digest(settings.admin.token_file, of="The updater's")))],
    )
    app.state.database = database
    app.add_middleware(CatchExceptionMiddleware, show_errors=settings.is_dev_environment())
    app.add_middleware(RequestIDLoggerMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(CommandError, command_refused)
    app.include_router(router)
    app.include_router(updates_router)
    app.include_router(going_back_router)
    app.include_router(restore_tests_router)
    app.include_router(self_check_router)
    return app


@contextlib.asynccontextmanager
async def serve_admin_api(settings: JessSettings, database: Database) -> AsyncIterator[tuple[str, int]]:
    """Serve the admin API until the block ends, and give the address it listens on. Raise if it can't listen."""
    app, admin = create_admin_app(settings, database), settings.admin
    async with serve_beside(app, admin.host, admin.port, name="The admin API") as address:
        yield address
