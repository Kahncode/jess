"""An answer passed on as it arrives: the same checks as a whole one, and the key masked wherever chunks end."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from structlog.testing import capture_logs

from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import AddressNotAllowedError, NoAnswerError
from jess_secrets.crypto import new_key
from jess_secrets.streaming import Masker
from jess_secrets.vault import Vault
from shared.forward_contract import ForwardRequest
from shared.secrets_contract import Used
from shared.sign_in_contract import Provider, connection_name
from tests.fake_openrouter import KEY, FakeOpenRouter, Reply
from tests.model_desk import served
from tests.secrets_service import details

USER = UUID("01900000-0000-7000-8000-000000000001")
RUN = UUID("01900000-0000-7000-8000-0000000000aa")
LEASE = {"run": RUN, "token": 1, "expires_at": "2999-01-01T00:00:00Z"}


@pytest.fixture
def outside() -> FakeOpenRouter:
    return FakeOpenRouter()


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    return Vault.open(tmp_path / "vault.db", new_key())


@pytest.fixture
async def secrets(vault: Vault, outside: FakeOpenRouter, tmp_path: Path) -> AsyncIterator[SecretsClient]:
    async with served(vault, outside, tmp_path) as client:
        yield client


def _request(vault: Vault, connection: str = "openrouter", **given: Any) -> ForwardRequest:  # noqa: ANN401
    secret_id = vault.store(user=USER, details=details(connection), value=KEY)
    request = {"user": USER, "connection": connection, "secret_id": secret_id, "run": LEASE, "method": "POST"}
    return ForwardRequest.model_validate(request | {"url": "https://openrouter.ai/api/v1/chat/completions"} | given)


def _uses(vault: Vault) -> list[Used]:
    return [event.happened for event in vault.events(0) if isinstance(event.happened, Used)]


async def test_each_part_arrives_before_the_next_and_leaving_ends_the_request(
    secrets: SecretsClient, vault: Vault, outside: FakeOpenRouter
) -> None:
    reply = outside.answer = Reply([b"first", b"second"], gate=asyncio.Event())

    async with asyncio.timeout(10):
        opened = await secrets.stream(_request(vault))
        first = await anext(opened.chunks())
        await opened.aclose()
        await reply.closed.wait()

    assert (opened.head.status, first) == (200, b"first")
    assert _uses(vault) == [Used(connection="openrouter", run=RUN, host="openrouter.ai")]


@pytest.mark.parametrize(
    "change",
    [
        {"url": "https://evil.example/api/v1/chat/completions"},
        {"url": "https://openrouter.ai.evil.example/"},
        {"url": "http://openrouter.ai/"},
        # Their requests have rules of their own, which only the other route checks
        {"connection": connection_name(Provider.GOOGLE, RUN)},
        {"connection": "google-maps"},
    ],
)
async def test_what_the_secret_may_not_do_is_refused_before_anything_is_sent(
    secrets: SecretsClient, vault: Vault, outside: FakeOpenRouter, change: dict[str, Any]
) -> None:
    with pytest.raises(AddressNotAllowedError):
        await secrets.stream(_request(vault, **change))
    assert (outside.calls, _uses(vault)) == ([], [])


async def test_a_reply_cut_by_the_service_is_never_taken_for_a_whole_one_and_shows_no_key(
    secrets: SecretsClient, vault: Vault, outside: FakeOpenRouter, capsys: pytest.CaptureFixture[str]
) -> None:
    outside.answer = Reply([b"half " + KEY[:5].encode(), KEY[5:].encode() + b" a"], cut=True)
    read: list[bytes] = []

    async def read_all() -> None:
        opened = await secrets.stream(_request(vault))
        async for chunk in opened.chunks():
            read.append(chunk)  # noqa: PERF401 - kept when the next one fails

    with capture_logs() as events, pytest.raises(NoAnswerError):
        await read_all()

    assert b"".join(read) == b"half [secret] a"
    assert KEY not in repr(events) + "".join(capsys.readouterr())


async def test_an_error_quoting_the_key_is_neither_answered_nor_logged(
    secrets: SecretsClient, vault: Vault, outside: FakeOpenRouter
) -> None:
    outside.answer = httpx2.LocalProtocolError(f"Illegal header value b'Bearer {KEY}'")
    with capture_logs() as events, pytest.raises(NoAnswerError):
        await secrets.stream(_request(vault))
    assert KEY not in repr(events)


@pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 100])
def test_the_key_is_masked_however_it_is_split(size: int) -> None:
    text = b"aab aaab key=aabaab, aabaab" + b"aabaab aaba"
    masker = Masker("aabaab")
    parts = [masker.feed(text[start : start + size]) for start in range(0, len(text), size)]
    assert b"".join([*parts, masker.rest()]) == text.replace(b"aabaab", b"[secret]")


def test_what_cannot_be_the_key_is_not_held_back() -> None:
    assert Masker("sk-1").feed(b"hello s") == b"hello "
