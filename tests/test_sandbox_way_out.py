"""A run's way out of the sandbox (tech §1.4): through the proxy with a token it never sees, or none at all."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from jess.sandbox.client import Program, RunRefusedError
from jess_sandbox.way_out import with_token
from tests.sandbox_desk import python, running_sandbox

TOKEN = "invented.run.token"  # noqa: S105 - as it says
_WITHIN_SECONDS = 20
_ASKS = """
import os, urllib.request
answer = urllib.request.urlopen(urllib.request.Request("http://api.example.com/rates", headers={"Proxy-Authorization": "mine"}))
print(answer.read().decode(), os.environ["SSL_CERT_FILE"])
print("token" if "invented.run" in repr(dict(os.environ)) else "no token")
"""


@asynccontextmanager
async def _a_proxy(heard: list[bytes]) -> AsyncIterator[tuple[str, int]]:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        heard.append(await reader.readuntil(b"\r\n\r\n"))
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 5\r\n\r\n3.0 %")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    async with server:
        yield "127.0.0.1", server.sockets[0].getsockname()[1]


async def test_a_run_s_requests_go_through_the_proxy_with_a_token_it_never_sees(tmp_path: Path) -> None:
    heard: list[bytes] = []
    async with _a_proxy(heard) as proxy, running_sandbox(tmp_path, proxy) as sandbox, asyncio.timeout(_WITHIN_SECONDS):
        ended = await sandbox.jess.run(python(_ASKS, way_out=TOKEN), for_chat=True)
    assert ended.out.decode().splitlines() == ["3.0 % /etc/jess/ca/ca.crt", "no token"], ended.err
    (head,) = heard
    assert head.startswith(b"GET http://api.example.com/rates HTTP/1.1\r\n")
    assert head.count(b"roxy-") == 1
    assert f"Proxy-Authorization: Bearer {TOKEN}".encode() in head


async def test_without_a_way_out_a_run_has_nothing_to_call(tmp_path: Path) -> None:
    heard: list[bytes] = []
    code = "import os; print([name for name in os.environ if 'proxy' in name.lower() or 'CERT' in name])"
    async with _a_proxy(heard) as proxy, running_sandbox(tmp_path, proxy) as sandbox, asyncio.timeout(_WITHIN_SECONDS):
        ended = await sandbox.jess.run(python(code), for_chat=True)
    assert (ended.out, heard) == (b"[]\n", [])


def test_a_tunnel_stays_open_and_any_other_request_closes_so_that_none_goes_without_a_token() -> None:
    asked = b"\r\nHost: a\r\nConnection: keep-alive\r\nproxy-authorization: Basic eDp5\r\n\r\n"
    ours = b"\r\nProxy-Authorization: Bearer " + TOKEN.encode()
    assert (
        with_token(b"CONNECT a:443 HTTP/1.1" + asked, TOKEN)
        == b"CONNECT a:443 HTTP/1.1" + ours + b"\r\nHost: a\r\n\r\n"
    )
    closed = b"GET http://a/ HTTP/1.1" + ours + b"\r\nConnection: close\r\nHost: a\r\n\r\n"
    assert with_token(b"GET http://a/ HTTP/1.1" + asked, TOKEN) == closed


@pytest.mark.parametrize(
    "environment", [{"JESS_KEY": "sk-invented-real-key"}, {"HTTPS_PROXY": "http://elsewhere:1"}, {"JESS_KEYS": "x"}]
)
async def test_a_key_itself_and_a_proxy_of_its_own_are_never_given(tmp_path: Path, environment: dict[str, str]) -> None:
    async with running_sandbox(tmp_path) as sandbox:
        with pytest.raises(RunRefusedError):
            await sandbox.jess.run(Program(("true",), environment=environment), for_chat=True)
