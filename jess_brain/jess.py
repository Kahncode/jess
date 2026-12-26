"""What `brain` asks of `jess` (jess/api/brain_relay.py): which model to build the index with, and how long its numbers are."""

import json
import urllib.request
from dataclasses import dataclass
from typing import Any

from jess_brain.places import Places

_TIMEOUT_SECONDS = 60
# Nothing of yours: it is sent only to count the numbers that come back
_TRY = "brain"
# Never through a proxy an environment may name
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


@dataclass(frozen=True)
class Wanted:
    """The model you picked, None for a search by words alone. `ready`: its calls would be made now."""

    model: str | None
    ready: bool


class Jess:
    def __init__(self, places: Places) -> None:
        self._places = places

    def wanted(self) -> Wanted | None:
        """None: `jess` doesn't answer."""
        said = self._ask("/model")
        if said is None or not isinstance(said.get("model"), str | None):
            return None
        return Wanted(said.get("model"), said.get("ready") is True)

    def size(self, model: str) -> int | None:
        """How many numbers the model gives for a text. None: it can't be called now."""
        said = self._ask("/v1/embeddings", {"model": model, "input": _TRY})
        try:
            return len(said["data"][0]["embedding"]) or None if said else None
        except KeyError, IndexError, TypeError:
            return None

    def _ask(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any] | None:
        data = None if body is None else json.dumps(body).encode()
        try:
            headers = {"authorization": f"Bearer {self._places.token()}", "content-type": "application/json"}
            request = urllib.request.Request(f"{self._places.jess}{path}", data, headers)  # noqa: S310 - `jess`, over HTTP
            with _OPENER.open(request, timeout=_TIMEOUT_SECONDS) as answer:
                said = json.load(answer)
        except OSError, ValueError:
            return None
        return said if isinstance(said, dict) else None
