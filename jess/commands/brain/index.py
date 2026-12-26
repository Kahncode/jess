"""
GBrain's index of the brain, asked over MCP (tech §6.2, D137).

Of its answer only the typed results are read: a page, a passage and a score each. The notices and instructions it adds
for agents come in other parts of the answer, which are never looked at. Those inside a passage go when the passage is
checked against the page (`jess.commands.brain.search`).
"""

import json
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import Any

import httpx2
from pydantic import BaseModel, FiniteFloat, TypeAdapter, ValidationError

from jess.settings import BrainSettings

# Longer than a question takes to be compared by its meaning; then the words in the files answer
_TIMEOUT_SECONDS = 8
_TOOL = "query"
# Whether the index has a model, as the container says beside GBrain's answer (jess_brain/door.py)
_SEARCHED_BY = "x-jess-searched-by"


class IndexUnavailableError(Exception):
    """GBrain doesn't answer, or not with results: its index may be being built."""


class IndexRow(BaseModel):
    # The page's path as GBrain spells it: `companies/contoso`
    slug: str
    chunk_text: str
    score: FiniteFloat


class _Part(BaseModel):
    text: str = ""


class _Retrieval(BaseModel):
    degraded: list[Any] = []


class _Meta(BaseModel):
    retrieval: _Retrieval = _Retrieval()


class _Result(BaseModel):
    content: list[_Part]
    meta: _Meta = _Meta()
    isError: bool = False  # noqa: N815 - MCP's name


class _Reply(BaseModel):
    result: _Result


@dataclass(frozen=True)
class IndexAnswer:
    rows: list[IndexRow]
    # The question was compared by its meaning too, not by its words alone
    by_meaning: bool


_ROWS = TypeAdapter(list[IndexRow])


def read_answer(body: bytes, *, has_model: bool) -> IndexAnswer:
    """The results alone. `IndexUnavailableError` for anything else than an answer with results."""
    try:
        said = json.loads(_message(body))
        # MCP's `_meta`, a name Pydantic keeps for itself
        result = said.get("result", {})
        reply = _Reply.model_validate({"result": {**result, "meta": result.get("_meta", {})}}).result
        if reply.isError or not reply.content:
            raise IndexUnavailableError
        rows = _ROWS.validate_json(reply.content[0].text)
    except (ValueError, ValidationError, AttributeError, TypeError) as error:
        raise IndexUnavailableError from error
    # Degraded: a part of the search failed, as the model's at the spending limit
    return IndexAnswer(rows, by_meaning=has_model and not reply.meta.retrieval.degraded)


def _message(body: bytes) -> bytes:
    """The JSON-RPC message, which may come as the last event of a stream."""
    events = [line.removeprefix(b"data:") for line in body.splitlines() if line.startswith(b"data:")]
    return events[-1] if events else body


class BrainIndex:
    def __init__(self, settings: BrainSettings, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        """`transport`: tests answer for GBrain."""
        self._url = settings.url
        self._token_file: Path | None = settings.token_file
        self._client = httpx2.AsyncClient(transport=transport, timeout=_TIMEOUT_SECONDS, trust_env=False)

    async def close(self) -> None:
        await self._client.aclose()

    async def search(self, query: str, limit: int) -> IndexAnswer:
        """The passages it finds, the best first."""
        if self._url is None or self._token_file is None:
            raise IndexUnavailableError
        asked = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": _TOOL, "arguments": {"query": query, "limit": limit}},
        }
        try:
            headers = {
                "accept": "application/json, text/event-stream",
                "authorization": f"Bearer {self._token_file.read_text(encoding='utf-8').strip()}",
            }
            answer = await self._client.post(f"{str(self._url).rstrip('/')}/mcp", json=asked, headers=headers)
        except (httpx2.HTTPError, OSError) as error:
            raise IndexUnavailableError from error
        if answer.status_code != HTTPStatus.OK:
            raise IndexUnavailableError
        return read_answer(answer.content, has_model=answer.headers.get(_SEARCHED_BY) == "meaning")
