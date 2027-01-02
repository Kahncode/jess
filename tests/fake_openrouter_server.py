"""
The fake OpenRouter over HTTP, for the end-to-end tests' stack (tests/e2e/compose.yaml).

`python -m tests.fake_openrouter_server [--host HOST] [--port PORT]`. It answers for OpenRouter's host, as `secrets`
reaches it (`jess_secrets.elsewhere`). Under any other host is `/control`, where a test says what the models say and
hear next (docs/guides/end-to-end.md). A call nothing was said for is refused, so that no journey
passes on it.
"""

import argparse
import asyncio
from typing import Any

import httpx2
import uvicorn
from fastapi import FastAPI, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from shared.models_contract import PLACE_HOSTS, Place
from tests.fake_openrouter import LARGE, SMALL, FakeOpenRouter, calls, listed, says

# Room for a real chat, unlike the models of the tests that count tokens
_ROOM = {"context_length": 200_000, "top_provider": {"max_completion_tokens": 8_000}}
# Longer than any journey, as the fake Google's
_IDLE_SECONDS = 600


class NextReply(BaseModel):
    """What a model answers one call: words, or a tool it calls. `held`: it begins, and ends once released."""

    model_config = ConfigDict(extra="forbid")
    says: str = ""
    calls: str | None = None
    arguments: dict[str, Any] = {}
    held: bool = False


class _Models:
    def __init__(self) -> None:
        self.fake = FakeOpenRouter()
        self.fake.models = [
            listed(LARGE, "0.000004", "0.00002", **_ROOM),
            listed(SMALL, "0.000001", "0.000005", **_ROOM),
        ]
        self.fake.answer = status.HTTP_501_NOT_IMPLEMENTED
        self.fake.said = [status.HTTP_501_NOT_IMPLEMENTED]
        self.released = asyncio.Event()

    def add(self, reply: NextReply) -> None:
        gate = self.released if reply.held else None
        made = calls(reply.calls, gate=gate, **reply.arguments) if reply.calls else says(reply.says, gate=gate)
        self.fake.answers = [*self.fake.answers, made]


async def _asked(request: Request) -> list[str]:
    """What the models were given to read since the reset, each call as it was sent."""
    return [call.content.decode() for call in request.app.state.models.fake.calls]


def create_app() -> FastAPI:
    app = FastAPI(title="A fake OpenRouter", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.models = _Models()
    app.get("/control/asked")(_asked)

    @app.middleware("http")
    async def _by_host(request: Request, call_next) -> Response:  # noqa: ANN001 - Starlette's own
        if request.url.hostname != PLACE_HOSTS[Place.OPENROUTER]:
            return await call_next(request)
        address = str(request.url.replace(scheme="https", netloc=PLACE_HOSTS[Place.OPENROUTER]))
        asked = httpx2.Request(request.method, address, headers=request.headers.raw, content=await request.body())
        answered = app.state.models.fake(asked)
        kept = {name: value for name, value in answered.headers.items() if name != "content-length"}
        if answered.is_stream_consumed:
            # A whole answer, such as the models: read already
            return Response(answered.content, answered.status_code, kept)
        return StreamingResponse(answered.aiter_raw(), answered.status_code, kept)

    @app.get("/health")
    def health() -> str:
        return "ok"

    @app.post("/control/reset", status_code=status.HTTP_204_NO_CONTENT)
    async def reset() -> None:
        """Nothing to say, and what was held ends."""
        app.state.models.released.set()
        app.state.models = _Models()

    @app.post("/control/replies", status_code=status.HTTP_204_NO_CONTENT)
    async def add_replies(replies: list[NextReply]) -> None:
        """What the next calls answer, in order, after those given before."""
        for reply in replies:
            app.state.models.add(reply)

    @app.post("/control/said", status_code=status.HTTP_204_NO_CONTENT)
    async def add_said(said: list[str]) -> None:
        """What is heard in the next pieces of recordings, in order, after those given before. Then none is."""
        app.state.models.fake.said[-1:-1] = said

    @app.post("/control/release", status_code=status.HTTP_204_NO_CONTENT)
    async def release() -> None:
        """Every reply held so far ends, those not asked for yet too."""
        app.state.models.released.set()
        app.state.models.released = asyncio.Event()

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve a fake OpenRouter, for the end-to-end tests.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning", timeout_keep_alive=_IDLE_SECONDS)
