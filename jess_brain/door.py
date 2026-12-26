"""
The one address of the container, for `jess` alone: `POST /mcp`, passed on to GBrain, and `GET /health`.

GBrain listens inside the container only: its admin pages and its sign-in are reachable from nowhere. `jess` presents
the token they share, and GBrain gets its own, which reads and does nothing else.
"""

import hmac
import urllib.request
from collections.abc import Mapping
from http import HTTPStatus
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import override

from jess_brain.keeper import Built, Keeper
from jess_brain.places import Places

# What the index can be searched by, which GBrain's answer doesn't always tell (jess/commands/brain/index.py)
SEARCHED_BY = "x-jess-searched-by"
_MOST_BYTES = 64 * 1024
_TIMEOUT_SECONDS = 30
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Door(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, places: Places, keeper: Keeper) -> None:
        super().__init__((places.door_host, places.door_port), _Handler)
        self.places, self.keeper = places, keeper


class _Handler(BaseHTTPRequestHandler):
    server: Door  # pyright: ignore[reportIncompatibleVariableOverride]
    timeout = _TIMEOUT_SECONDS

    def do_GET(self) -> None:
        if self.path != "/health":
            self._answer(HTTPStatus.NOT_FOUND)
        else:
            self._answer(HTTPStatus.OK if self.server.keeper.healthy else HTTPStatus.SERVICE_UNAVAILABLE)

    def do_POST(self) -> None:
        if self.path != "/mcp":
            self._answer(HTTPStatus.NOT_FOUND)
            return
        presented = self.headers.get("authorization", "").removeprefix("Bearer ").encode()
        if not hmac.compare_digest(presented, self.server.places.token().encode()):
            self._answer(HTTPStatus.UNAUTHORIZED)
            return
        length = self.headers.get("content-length", "")
        if not length.isdigit() or int(length) > _MOST_BYTES:
            self._answer(HTTPStatus.CONTENT_TOO_LARGE)
            return
        body = self.rfile.read(int(length))
        # Being built, or starting
        if (serving := self.server.keeper.serving) is None:
            self._answer(HTTPStatus.SERVICE_UNAVAILABLE)
            return
        self._pass_on(body, serving)

    def _pass_on(self, body: bytes, serving: Built) -> None:
        headers = {
            "authorization": f"Bearer {serving.token}",
            "content-type": "application/json",
            "accept": "application/json, text/event-stream",
        }
        request = urllib.request.Request(f"{self.server.places.gbrain}/mcp", body, headers)  # noqa: S310 - GBrain, here
        try:
            with _OPENER.open(request, timeout=_TIMEOUT_SECONDS) as answer:
                said, kind = answer.read(), answer.headers.get("content-type", "application/json")
        # It stopped, or was stopped for another index, perhaps halfway through its answer
        except OSError, HTTPException:
            self._answer(HTTPStatus.BAD_GATEWAY)
            return
        searched = "words" if serving.model is None else "meaning"
        self._answer(HTTPStatus.OK, said, {"content-type": kind, SEARCHED_BY: searched})

    def _answer(self, status: HTTPStatus, body: bytes = b"", headers: Mapping[str, str] | None = None) -> None:
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    @override
    def log_message(self, format: str, *args: object) -> None:
        """Nothing for each search."""
