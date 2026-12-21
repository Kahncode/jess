"""
Jess's own HTTP endpoints, on the host's 127.0.0.1.

The app's `/health` and `/ready`, and the admin API (jess/api/admin.py) that pauses Jess for an update, gives the
update mode, takes offers and results, with the updater's token. The token is read from its file for each call, and
sent only as a header: it never reaches an argument, a log line or an error message.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from jess_host.update.ports import Answer, Health, Mode, Pause, PauseStatus, Release, UpdateError

TIMEOUT_SECONDS = 30


def _request(url: str, method: str = "GET", token: str | None = None, body: object = None) -> tuple[int, Any]:
    headers = {"Accept": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    data = None if body is None else json.dumps(body).encode()
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data, headers, method=method)  # noqa: S310 - http://127.0.0.1 only
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read() or b"null")
        except ValueError:
            body = None
        return error.code, body


class Admin:
    def __init__(self, port: int, token_file: Path) -> None:
        self.base = f"http://127.0.0.1:{port}/admin"
        self.token_file = token_file

    def call(self, method: str, path: str, body: object = None) -> dict[str, Any]:
        try:
            token = self.token_file.read_text(encoding="utf-8").strip()
        except OSError as error:
            msg = f"Can't read the updater's token in {self.token_file}: {error.strerror}"
            raise UpdateError(msg) from error
        try:
            code, answer = _request(f"{self.base}{path}", method, token, body)
        except (OSError, ValueError) as error:
            msg = f"The admin API doesn't answer {method} {path}: {_reason(error)}"
            raise UpdateError(msg) from error
        if code != 200 or not isinstance(answer, dict):  # noqa: PLR2004 - OK
            msg = f"The admin API answered {method} {path.partition('?')[0]} with {code}"
            raise UpdateError(msg)
        return answer

    def status(self, path: str = "/drain-status", method: str = "GET") -> PauseStatus:
        body = self.call(method, path)
        try:
            return PauseStatus(Pause(body["pause"]), int(body["running_jobs"]))
        except (KeyError, ValueError, TypeError) as error:
            msg = f"The admin API's answer to {path} can't be read"
            raise UpdateError(msg) from error


def health(port: int) -> Health:
    base = f"http://127.0.0.1:{port}"
    try:
        code, alive = _request(f"{base}/health")
        version = alive.get("version") if code == 200 and isinstance(alive, dict) else None  # noqa: PLR2004
        code, ready = _request(f"{base}/ready")
    except OSError, ValueError:
        return Health(None, ready=False, seconds_since_tick=None)
    tick = ready.get("seconds_since_worker_tick") if isinstance(ready, dict) else None
    return Health(
        version if isinstance(version, str) else None,
        ready=code == 200,  # noqa: PLR2004
        seconds_since_tick=float(tick) if isinstance(tick, int | float) else None,
    )


def _reason(error: BaseException) -> str:
    return str(getattr(error, "reason", None) or error)


class Updates:
    """Updates that ask first, and the results, through the admin API (jess/api/admin_updates.py)."""

    def __init__(self, admin: Admin) -> None:
        self.admin = admin

    def mode(self) -> Mode:
        try:
            return Mode(self.admin.call("GET", "/updates/mode")["mode"])
        except (KeyError, ValueError) as error:
            msg = "The admin API's update mode can't be read"
            raise UpdateError(msg) from error

    def offer(self, target: Release, running: str, notes: str) -> None:
        body = {"version": target.version, "image": target.image, "running_version": running, "notes": notes}
        self.admin.call("POST", "/updates/offers", body)

    def answer(self, target: Release) -> Answer | None:
        query = urllib.parse.urlencode({"image": target.image})
        found = self.admin.call("GET", f"/updates/offers/{urllib.parse.quote(target.version)}?{query}")
        try:
            return None if found["answer"] is None else Answer(found["answer"])
        except (KeyError, ValueError) as error:
            msg = f"The admin API's answer about {target.version} can't be read"
            raise UpdateError(msg) from error

    def report(self, result: dict[str, str | None]) -> None:
        self.admin.call("POST", "/updates/results", result)
