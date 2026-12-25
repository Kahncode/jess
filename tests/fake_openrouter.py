"""An OpenRouter beyond `secrets`: its key, its models with prices, and a reply a test holds, cuts or refuses."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx2

from shared.models_contract import MODELS_HOST

KEY = "sk-or-v1-7c0f5e21"
# $4 and $20 a million tokens, read and written; then $1 and $5
LARGE, SMALL = "cedar/large", "cedar/small"


def listed(model: str, prompt: str, completion: str, **given: Any) -> dict[str, Any]:  # noqa: ANN401
    return {
        "id": model,
        "name": model.title(),
        "context_length": 1000,
        "pricing": {"prompt": prompt, "completion": completion},
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "top_provider": {"max_completion_tokens": 100},
        "supported_parameters": ["tools"],
    } | given


def event(**said: Any) -> bytes:  # noqa: ANN401
    whole = {"id": "gen-1", "object": "chat.completion.chunk", "created": 1, "model": LARGE, "provider": "Cedar"}
    return b"data: " + json.dumps(whole | {"choices": []} | said).encode() + b"\n\n"


def words(text: str, finish: str | None = None) -> bytes:
    choice = {"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": finish}
    return event(choices=[choice | {"native_finish_reason": finish}])


USAGE = event(usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12, "cost": 0.00008})
REPLY = [words("Good "), words("morning", "stop"), USAGE, b"data: [DONE]\n\n"]


class Reply(httpx2.AsyncByteStream):
    """The parts of a body, one by one. With `gate`, all but the first wait for it; `cut` breaks the line at the end."""

    def __init__(self, parts: list[bytes], *, gate: asyncio.Event | None = None, cut: bool = False) -> None:
        self._parts, self._gate, self._cut = parts, gate, cut
        self.closed = asyncio.Event()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for number, part in enumerate(self._parts):
            if number and self._gate is not None:
                await self._gate.wait()
            yield part
        if self._cut:
            raise httpx2.ReadError("cut")  # noqa: EM101

    async def aclose(self) -> None:
        self.closed.set()


class FakeOpenRouter:
    def __init__(self) -> None:
        self.key = KEY
        self.models = [listed(LARGE, "0.000004", "0.00002"), listed(SMALL, "0.000001", "0.000005")]
        # What is left of the key's own limit, and of the account's credit; None: OpenRouter won't say
        self.limit_left: float | None = None
        self.credit: float | None = 5
        # What the next calls answer: a reply, or an error's status
        self.answer: Reply | int | httpx2.HTTPError = Reply(REPLY)
        self.calls: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == MODELS_HOST
        if request.headers["authorization"] != f"Bearer {self.key}":
            return httpx2.Response(401, json={"error": {"code": 401, "message": f"No key {self.key}"}})
        if request.url.path == "/api/v1/key":
            data = {"label": "sk-or-v1-7c0...e21", "limit_remaining": self.limit_left}
            return httpx2.Response(200, json={"data": data})
        if request.url.path == "/api/v1/credits":
            return self._credits()
        if request.url.path == "/api/v1/models":
            return httpx2.Response(200, json={"data": self.models})
        assert request.url.path == "/api/v1/chat/completions"
        return self._complete(request)

    def _credits(self) -> httpx2.Response:
        if self.credit is None:
            return httpx2.Response(403, json={"error": {"code": 403, "message": "Only management keys"}})
        return httpx2.Response(200, json={"data": {"total_credits": self.credit + 2, "total_usage": 2}})

    def _complete(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        if isinstance(self.answer, httpx2.HTTPError):
            raise self.answer
        if isinstance(self.answer, int):
            return httpx2.Response(self.answer, json={"error": {"code": self.answer, "message": "no"}})
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=self.answer)
