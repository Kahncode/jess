"""The broker: a secret goes to its own connection's hosts and nowhere else, and never comes back (tech §1.5, §6.1)."""

import base64
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from structlog.testing import capture_logs

from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.models_contract import PLACE_HOSTS, Place
from shared.secrets_contract import Used
from tests.secrets_service import TOKEN, details, service

USER = UUID("01900000-0000-7000-8000-000000000001")
RUN = UUID("01900000-0000-7000-8000-0000000000aa")
VALUE = "sk-broker-6d1f"


class Outside:
    """The services beyond `secrets`: every request that reached one, and the answer to give."""

    def __init__(self) -> None:
        self.reached: list[httpx2.Request] = []
        self.answer: httpx2.Response | Exception = httpx2.Response(200, content=b"ok")

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.reached.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@dataclass
class Bench:
    """The service with one secret, the outside it sends to, and a request it sends as it is."""

    client: httpx2.AsyncClient
    vault: Vault
    outside: Outside
    request: dict[str, Any]

    async def send(self, **change: Any) -> httpx2.Response:  # noqa: ANN401
        return await self.client.post("/forward", json=self.request | change)

    def uses(self) -> list[Used]:
        return [event.happened for event in self.vault.events(0) if isinstance(event.happened, Used)]


@pytest.fixture
async def bench(tmp_path: Path) -> AsyncIterator[Bench]:
    vault, outside = Vault.open(tmp_path / "vault.db", new_key()), Outside()
    hosts = ["openrouter.ai", "example.com:8443"]
    secret_id = vault.store(user=USER, details=details(allowed_hosts=hosts), value=VALUE)
    request = {
        "user": str(USER),
        "connection": "openrouter",
        "secret_id": str(secret_id),
        "run": {"run": str(RUN), "token": 1, "expires_at": "2999-01-01T00:00:00Z"},
        "method": "POST",
        "url": "https://openrouter.ai/api/v1/chat",
        "headers": {"X-Title": "Jess", "authorization": "Bearer another"},
        "body": base64.b64encode(b"hello").decode(),
    }
    transport = httpx2.ASGITransport(service(vault, outside))
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with httpx2.AsyncClient(transport=transport, base_url="http://secrets:8082", headers=headers) as client:
        yield Bench(client, vault, outside, request)


async def test_a_request_goes_out_with_its_secret_and_the_use_is_recorded(bench: Bench) -> None:
    answered = (await bench.send()).json()

    assert (answered["status"], base64.b64decode(answered["body"])) == (200, b"ok")
    (sent,) = bench.outside.reached
    assert (str(sent.url), sent.content, sent.headers["x-title"]) == (bench.request["url"], b"hello", "Jess")
    assert sent.headers.get_list("authorization") == [f"Bearer {VALUE}"]
    assert bench.uses() == [Used(connection="openrouter", run=RUN, host="openrouter.ai")]


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"connection": "slack"}, "wrong_connection"),
        ({"user": str(RUN)}, "wrong_connection"),
        *(
            ({"url": url}, "address_not_allowed")
            for url in (
                "https://evil.example/api",
                "https://sub.openrouter.ai/",
                "https://openrouter.ai.evil.example/",
                "https://openrouter.ai@evil.example/",
                "https://evil.example\\@openrouter.ai/",
                "https://openrouter.ai:8443/",
                "https://example.com/",
                "http://openrouter.ai/",
                "//openrouter.ai/",
                "not an address",
            )
        ),
        # Another site behind the allowed one's address
        ({"headers": {"Host": "evil.example"}}, "header_not_allowed"),
        ({"secret_header": "Proxy-Authorization"}, "header_not_allowed"),
        ({"secret_header": "host"}, "header_not_allowed"),
        ({"secret_id": str(RUN)}, "not_found"),
    ],
)
async def test_anything_but_the_secrets_own_connection_and_hosts_is_refused(
    bench: Bench, change: dict[str, Any], error: str
) -> None:
    refused = await bench.send(**change)

    assert refused.json() == {"error": error}
    assert (bench.outside.reached, bench.uses()) == ([], [])


@pytest.mark.parametrize("place", list(Place))
async def test_the_key_of_a_place_of_models_reaches_its_own_host_alone(bench: Bench, place: Place) -> None:
    """Security: also a key saved with more hosts than its place's (D212)."""
    hosts = [*PLACE_HOSTS.values(), "example.com"]
    key = bench.vault.store(user=USER, details=details(connection=place, allowed_hosts=hosts), value=VALUE)
    answers = {
        host: (await bench.send(connection=place, secret_id=str(key), url=f"https://{host}/v1/models")).status_code
        for host in hosts
    }
    assert answers == {host: 200 if host == PLACE_HOSTS[place] else 403 for host in hosts}
    assert [each.url.host for each in bench.outside.reached] == [PLACE_HOSTS[place]]


async def test_a_host_with_its_own_port_is_another_host(bench: Bench) -> None:
    secret = details(connection="example", allowed_hosts=["example.com", "example.com:8443"])
    secret_id = bench.vault.store(user=USER, details=secret, value=VALUE)
    answered = await bench.send(url="https://example.com:8443/", connection="example", secret_id=str(secret_id))

    assert answered.status_code == 200
    assert len(bench.outside.reached) == 1


async def test_a_redirect_is_answered_not_followed(bench: Bench) -> None:
    bench.outside.answer = httpx2.Response(307, headers={"Location": "https://evil.example/"})

    answered = (await bench.send()).json()

    assert (answered["status"], ["location", "https://evil.example/"] in answered["headers"]) == (307, True)
    assert len(bench.outside.reached) == 1


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        # A service that repeats what it was sent
        (httpx2.Response(401, headers={"X-Key": VALUE}, content=f"Unknown key {VALUE}".encode()), 200),
        # An HTTP library's error quotes the header it refused
        (httpx2.LocalProtocolError(f"Illegal header value b'Bearer {VALUE}'"), 502),
    ],
    ids=["repeated", "error"],
)
async def test_the_secret_is_in_no_answer_and_no_log(
    bench: Bench,
    capsys: pytest.CaptureFixture[str],
    answer: httpx2.Response | Exception,
    status: int,
) -> None:
    bench.outside.answer = answer
    with capture_logs() as events:
        answered = await bench.send()

    assert answered.status_code == status
    body = base64.b64decode(answered.json().get("body", "")).decode()
    assert VALUE not in answered.text + body + repr(events) + "".join(capsys.readouterr())
