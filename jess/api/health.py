"""
Health: `/health` says the process is alive, and which build runs; `/ready` says whether Jess can work.

Readiness is 503 unless the database answers and the worker ticked recently. The body tells the two apart.
"""

import asyncio
from http import HTTPStatus
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.tick import seconds_since_last_tick
from shared.core.logging import get_logger

router = APIRouter(tags=["health"])

# Probes usually give up after a few seconds: answer before they do, even when the database hangs
READY_TIMEOUT_SECONDS = 2


class Readiness(BaseModel):
    database: Literal["ok", "unavailable"]
    # unknown: the database is unavailable, so the worker's tick can't be read
    worker: Literal["ok", "stale", "unknown"]
    seconds_since_worker_tick: float | None


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"
    # The image's version and commit, so the updater can tell which release answers
    version: str
    commit: str


@router.get("/health")
@router.head("/health")
def health(request: Request) -> Liveness:
    settings: JessSettings = request.app.state.settings
    return Liveness(version=settings.app_version, commit=settings.app_commit)


@router.get("/ready", responses={HTTPStatus.SERVICE_UNAVAILABLE: {"model": Readiness}})
async def ready(request: Request, response: Response) -> Readiness:
    database: Database = request.app.state.database
    settings: JessSettings = request.app.state.settings
    try:
        async with asyncio.timeout(READY_TIMEOUT_SECONDS), database.transaction() as session:
            elapsed = await seconds_since_last_tick(session)
    except Exception as error:  # noqa: BLE001 - whatever the failure, the answer is "not ready"
        get_logger().warning("Not ready, the database check failed", error=repr(error))
        readiness = Readiness(database="unavailable", worker="unknown", seconds_since_worker_tick=None)
    else:
        fresh = elapsed is not None and elapsed <= settings.worker.stale_after_seconds
        readiness = Readiness(database="ok", worker="ok" if fresh else "stale", seconds_since_worker_tick=elapsed)
    if readiness.database != "ok" or readiness.worker != "ok":
        response.status_code = HTTPStatus.SERVICE_UNAVAILABLE.value
    return readiness
