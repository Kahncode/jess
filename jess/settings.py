from functools import cache
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator

from shared.core.config import DatabaseSettings, Section, Settings


class ApiSettings(Section):
    host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)


class WorkerSettings(Section):
    # Jobs run at once by one worker: background agent loops, scripts and the solver (tech §1.8)
    concurrency: int = Field(default=4, ge=1)
    # The worker writes a tick this often; readiness calls it stale once its last tick is older than `stale_after`
    tick_interval_seconds: float = Field(default=15, gt=0)
    stale_after_seconds: float = Field(default=60, gt=0)
    # A file the worker touches after each tick it records, so a container health check sees it without the
    # database (`python -m jess healthcheck worker`). None: no file, as in development and tests
    heartbeat_path: Path | None = None

    @model_validator(mode="after")
    def _stale_after_a_missed_tick(self) -> Self:
        # Shorter than the interval, readiness would call a healthy worker stale between two ticks
        if self.stale_after_seconds <= self.tick_interval_seconds:
            msg = "worker.stale_after_seconds must be longer than worker.tick_interval_seconds"
            raise ValueError(msg)
        return self


class WebSettings(Section):
    # The built web app (`web/dist`), served by the API. None in development, where Vite serves it
    dist: Path | None = None


class JessSettings(Settings):
    database: DatabaseSettings
    api: ApiSettings = ApiSettings()
    worker: WorkerSettings = WorkerSettings()
    web: WebSettings = WebSettings()


@cache
def get_settings() -> JessSettings:
    return JessSettings.load()
