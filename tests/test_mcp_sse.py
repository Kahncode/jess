"""A server that speaks only the older SSE (tech §5.2): its stream stays open, so all of it runs over real connections."""

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid7

import httpx2
from fastapi import FastAPI, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import HttpUrl, SecretStr

from jess.commands.mcp.client import Server, list_tools, session
from jess.commands.secrets.client import SecretsClient
from jess.settings import SecretsSettings
from jess_secrets.api import create_app
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.mcp_contract import McpServer, Way, mcp_connection
from tests.fake_mcp import ADDRESS, FakeMcp
from tests.secrets_service import TOKEN
from tests.serving import served


def _older(server: FakeMcp) -> FastAPI:
    """The same server, over SSE: a POST is only taken, and its answer comes in the stream."""
    app, answers = FastAPI(), asyncio.Queue[str]()

    async def events() -> AsyncIterator[str]:
        yield "event: endpoint\ndata: /messages?session=1\n\n"
        while True:
            yield f"event: message\ndata: {await answers.get()}\n\n"

    @app.get("/mcp")
    async def stream() -> StreamingResponse:
        return StreamingResponse(events(), media_type="text/event-stream")

    @app.post("/messages")
    async def message(request: Request) -> Response:
        answered = server(httpx2.Request("POST", ADDRESS, content=await request.body()))
        if answered.content:
            await answers.put(json.dumps(answered.json()))
        return Response(status_code=202)

    return app


class _ToHere(httpx2.AsyncHTTPTransport):
    """The web, for `secrets`: every host is the server of the test."""

    def __init__(self, address: str) -> None:
        super().__init__()
        self._address = httpx2.URL(address)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        here = request.url.copy_with(scheme="http", host=self._address.host, port=self._address.port)
        sent = httpx2.Request(request.method, here, headers=request.headers, stream=request.stream)
        return await super().handle_async_request(sent)


@contextmanager
def _secrets(folder: Path, server: FakeMcp) -> Iterator[SecretsClient]:
    vault = Vault.open(folder / "vault.db", new_key())
    token_file = folder / "secrets_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    with served(_older(server)) as there:
        outside = httpx2.AsyncClient(transport=_ToHere(there))
        with served(create_app(vault, SecretStr(TOKEN), folder, outside, "https://jess.test")) as here:
            yield SecretsClient(SecretsSettings(url=HttpUrl(here), token_file=token_file))


async def test_a_server_of_the_older_kind_is_found_out_and_read(tmp_path: Path) -> None:
    fake, user, connection = FakeMcp(lets="anyone"), uuid7(), mcp_connection(uuid7())
    with _secrets(tmp_path, fake) as client:
        kept = McpServer(user=user, connection=connection, address=ADDRESS, way=Way.OPEN, reads=("find_notes",))
        await client.keep_server(kept)
        server = Server(user, user, connection, ADDRESS, None)
        async with asyncio.timeout(30):
            listing = await list_tools(client, server)
            assert (listing.transport, [each.name for each in listing.tools]) == ("sse", ["add_note", "find_notes"])
            async with session(client, server, "sse") as opened:
                answer = await opened.use("find_notes", {"words": "milk"})
        await client.close()
    assert "Buy milk" in str(answer.content)
    assert fake.calls == [("find_notes", {"words": "milk"})]
