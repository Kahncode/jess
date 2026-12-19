"""
`python -m jess healthcheck api|worker`: the containers' health checks. Exit 0 when healthy, 1 otherwise.

- `api`: `/health` answers 200 on the API's port.
- `worker`: the worker touched its heartbeat file (`worker.heartbeat_path`) within `worker.stale_after_seconds`, which
  it does only after recording a tick in the database.
"""

import time
import urllib.request
from typing import Literal

from jess.settings import JessSettings

_TIMEOUT_SECONDS = 3


def api_is_healthy(settings: JessSettings) -> bool:
    url = f"http://127.0.0.1:{settings.api.port}/health"
    try:
        with urllib.request.urlopen(url, timeout=_TIMEOUT_SECONDS) as response:
            return response.status == 200  # noqa: PLR2004
    except OSError:
        return False


def worker_is_healthy(settings: JessSettings, now: float | None = None) -> bool:
    path = settings.worker.heartbeat_path
    if path is None:
        return False
    try:
        age = (time.time() if now is None else now) - path.stat().st_mtime
    except OSError:
        return False
    return age <= settings.worker.stale_after_seconds


def main(process: Literal["api", "worker"], settings: JessSettings) -> int:
    healthy = api_is_healthy(settings) if process == "api" else worker_is_healthy(settings)
    return 0 if healthy else 1
