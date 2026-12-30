"""How often one key may ask, by the API and MCP together (tech §1.20). Kept in memory: the API is one process."""

import time
from collections import deque
from collections.abc import Callable
from http import HTTPStatus
from uuid import UUID

from starlette.responses import JSONResponse

_WINDOW_SECONDS = 60


class AgentLimit:
    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._per_minute, self._clock = per_minute, clock
        self._asked: dict[UUID, deque[float]] = {}

    def refused(self, key_id: UUID) -> JSONResponse | None:
        """Count a request of this key, or answer 429 with when to try again."""
        now = self._clock()
        asked = self._asked.setdefault(key_id, deque())
        while asked and asked[0] <= now - _WINDOW_SECONDS:
            asked.popleft()
        if len(asked) < self._per_minute:
            asked.append(now)
            return None
        wait = max(1, round(asked[0] + _WINDOW_SECONDS - now))
        return JSONResponse(
            {"error": "too_many_requests", "detail": f"This key asked too often. Try again in {wait} seconds"},
            status_code=HTTPStatus.TOO_MANY_REQUESTS,
            headers={"Retry-After": str(wait)},
        )
