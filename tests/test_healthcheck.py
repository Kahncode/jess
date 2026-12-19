import os
from pathlib import Path

import pytest

from jess.db.database import Database
from jess.healthcheck import worker_is_healthy
from jess.settings import JessSettings, WorkerSettings
from jess.worker.tick import tick_once


def with_heartbeat(settings: JessSettings, path: Path | None) -> JessSettings:
    worker = WorkerSettings(tick_interval_seconds=15, stale_after_seconds=60, heartbeat_path=path)
    return settings.model_copy(update={"worker": worker})


async def test_a_recorded_tick_makes_the_worker_healthy(
    database: Database, settings: JessSettings, tmp_path: Path
) -> None:
    heartbeat = tmp_path / "heart beat é"
    await tick_once(database, heartbeat)
    assert worker_is_healthy(with_heartbeat(settings, heartbeat))


@pytest.mark.parametrize(("age", "healthy"), [(60, True), (61, False)])
def test_an_old_heartbeat_is_unhealthy(tmp_path: Path, age: int, *, healthy: bool) -> None:
    heartbeat = tmp_path / "heart beat é"
    heartbeat.touch()
    os.utime(heartbeat, (1_000_000, 1_000_000))
    settings = with_heartbeat(JessSettings.load(), heartbeat)
    assert worker_is_healthy(settings, now=1_000_000 + age) is healthy


@pytest.mark.parametrize("configured", [True, False])
def test_no_heartbeat_is_unhealthy(tmp_path: Path, *, configured: bool) -> None:
    settings = with_heartbeat(JessSettings.load(), tmp_path / "never written" if configured else None)
    assert not worker_is_healthy(settings)
