"""`secrets` asks an API for what was picked and allowed, at the hosts you accepted, and for nothing else (tech §5.8)."""

import base64
import json
from pathlib import Path
from typing import Any
from uuid import uuid7

import httpx2
import pytest

from jess.commands.mcp.apis.openapi import read_openapi
from jess_secrets.vault import Vault
from shared.mcp_contract import mcp_connection
from shared.secrets_contract import VALUE_MEDIA_TYPE
from tests.fake_api import BASE, DESCRIPTION, HOST, KEY, FakeApi
from tests.mcp_bench import USER, claim, open_vault
from tests.secrets_service import TOKEN, details, service

NOTE = {"body": {"text": "Call the plumber"}}
READS, ACTIONS = ("listNotes", "readNote"), ("addNote",)
REFUSED = {"error": "address_not_allowed"}


class Bench:
    def __init__(self, vault: Vault, api: FakeApi) -> None:
        self.api = api
        self.connection = mcp_connection(uuid7())
        transport = httpx2.ASGITransport(service(vault, api))
        headers = {"Authorization": f"Bearer {TOKEN}"}
        self.http = httpx2.AsyncClient(transport=transport, base_url="http://secrets:8082", headers=headers)

    def record(self, **changed: Any) -> dict[str, Any]:  # noqa: ANN401
        found = read_openapi(json.dumps(DESCRIPTION), None)
        assert found is not None
        picked = {each.name: each.pin.request for each in found.tools if each.name in {*READS, *ACTIONS}}
        operations = [{"name": name, "request": each.model_dump(mode="json")} for name, each in picked.items() if each]
        api = {"hosts": [HOST], "key": {"at": "header"}, "operations": operations, "routes": found.routes}
        record = {"user": str(USER), "connection": self.connection, "way": "key"}
        return record | {"reads": READS, "actions": ACTIONS, "api": api | changed}

    async def keep(self, record: dict[str, Any] | None = None) -> httpx2.Response:
        return await self.http.put("/mcp/servers", json=record or self.record())

    async def give_key(self, value: str = KEY) -> None:
        secret = details(self.connection, allowed_hosts=[HOST], standalone=False).model_dump(mode="json")
        opened = await self.http.post("/fields", json={"user": str(USER), "secret": secret})
        headers = {"Content-Type": VALUE_MEDIA_TYPE}
        saved = await self.http.post(f"/fields/{opened.json()['token']}", content=value.encode(), headers=headers)
        assert saved.status_code == 200, saved.text

    async def use(self, name: str, arguments: dict[str, Any], **given: Any) -> httpx2.Response:  # noqa: ANN401
        use = {"user": str(USER), "connection": self.connection, "name": name, "arguments": arguments}
        return await self.http.post("/mcp/apis/uses", json=use | given)


@pytest.fixture
async def bench(tmp_path: Path) -> Bench:
    bench = Bench(open_vault(tmp_path), FakeApi())
    assert (await bench.keep()).status_code == 204
    await bench.give_key()
    return bench


async def test_a_picked_read_goes_with_the_key_which_never_comes_back(bench: Bench) -> None:
    answer = await bench.use("listNotes", {"tag": "a&id=2 #é"})

    assert answer.status_code == 200, answer.text
    assert bench.api.asked() == [("GET", "/v1/notes?tag=a%26id%3D2%20%23%C3%A9")]
    said = json.loads(base64.b64decode(answer.json()["body"]))
    assert said == {"notes": {"1": "Buy milk"}, "sent": "Bearer [secret]"}


@pytest.mark.parametrize("name", ["deleteNote", "exportNotes", "archiveNote", "GET /v1/notes", "nothing"])
async def test_what_was_not_picked_is_refused_whatever_jess_asks(bench: Bench, name: str) -> None:
    """As a read, and as an effect with a yes to that very thing."""
    asked = claim(name, {"id": "1"})

    answers = [await bench.use(name, {"id": "1"}), await bench.use(name, {"id": "1"}, effect=asked)]

    assert [each.json() for each in answers] == [REFUSED, REFUSED]
    assert bench.api.requests == []


@pytest.mark.parametrize(
    "arguments",
    [
        {"id": "export"},
        {"id": "EXPORT"},
        {"id": "1/archive"},
        {"id": "1%2Farchive"},
        {"id": "1\\archive"},
        {"id": ".."},
        {"id": "."},
        {"id": "../../v2/users"},
        {"id": "export;a=1"},
        {"id": "1?admin=1"},
        {"id": "1#"},
        {"id": ""},
        {"id": " "},
        {"id": "export\n"},
        {"id": None},
        {"id": ["1"]},
        {},
        {"id": "1", "_method": "DELETE"},
        {"id": "1", "url": "https://evil.example.org"},
        {"id": "1", "Host": "evil.example.org"},
        {"id": "1", "body": {"_method": "DELETE"}},
    ],
)
async def test_an_argument_never_leads_to_another_operation_or_host(bench: Bench, arguments: dict[str, Any]) -> None:
    answer = await bench.use("readNote", arguments)

    assert (answer.json(), bench.api.requests) == (REFUSED, [])


async def test_what_looks_like_an_address_stays_a_value(bench: Bench) -> None:
    await bench.use("readNote", {"id": "@evil.example.org:443"})

    [sent] = bench.api.requests
    assert (sent.url.host, sent.url.raw_path) == (HOST, b"/v1/notes/%40evil.example.org%3A443")


@pytest.mark.parametrize("name", ["_method", ".method", "_METHOD"])
async def test_a_body_never_says_another_method(bench: Bench, name: str) -> None:
    body = {"body": {"text": "a", name: "DELETE"}}

    answer = await bench.use("addNote", body, effect=claim("addNote", body))

    assert (answer.json(), bench.api.requests) == (REFUSED, [])


async def test_a_post_leaves_only_as_it_was_allowed_and_once(bench: Bench) -> None:
    grant_id = str(uuid7())
    asked = claim("addNote", NOTE)
    same = {name: asked[name] for name in ("action", "target", "version", "digest", "tool")}
    grant = {"id": grant_id, "user": str(USER), "connection": bench.connection, "expires_at": "2999-01-01T00:00:00Z"}
    assert (await bench.http.post("/grants", json=grant | same)).status_code == 204

    refused = [await bench.use("addNote", NOTE), await bench.use("addNote", NOTE, effect=asked)]
    answers = [await bench.use("addNote", NOTE, effect=asked | {"grant": grant_id}) for _ in range(2)]

    assert [each.json() for each in refused] == [{"error": "effect_not_allowed"}] * 2
    assert [each.status_code for each in answers] == [200, 403]
    assert [(each.method, each.content) for each in bench.api.requests] == [("POST", b'{"text": "Call the plumber"}')]


async def test_jess_cannot_have_an_action_kept_as_a_read_nor_another_host(bench: Bench) -> None:
    as_a_read = bench.record() | {"reads": [*READS, *ACTIONS], "actions": []}
    elsewhere = bench.record(hosts=["evil.example.org"])
    moved = bench.record(hosts=[HOST, "evil.example.org"])

    answers = [await bench.keep(each) for each in (as_a_read, elsewhere, moved)]

    assert [each.status_code for each in answers] == [422, 422, 403]
    assert (await bench.use("listNotes", {})).status_code == 200


@pytest.mark.parametrize(
    ("key", "value", "sent"),
    [
        ({"at": "query", "name": "api_key"}, "a+b/c", ("/v1/notes?api_key=a%2Bb%2Fc", None)),
        ({"at": "header", "name": "X-Api-Key", "prefix": ""}, "a+b/c", ("/v1/notes", ("x-api-key", "a+b/c"))),
        ({"at": "basic"}, "me:password", ("/v1/notes", ("authorization", "Basic bWU6cGFzc3dvcmQ="))),
    ],
)
async def test_the_key_goes_where_the_api_takes_it(
    tmp_path: Path, key: dict[str, str], value: str, sent: tuple[str, tuple[str, str] | None]
) -> None:
    bench = Bench(open_vault(tmp_path), FakeApi(key=None))
    await bench.keep(bench.record(key=key))
    await bench.give_key(value)

    answer = await bench.use("listNotes", {})

    [request] = bench.api.requests
    assert request.url.raw_path.decode() == sent[0]
    assert sent[1] is None or request.headers[sent[1][0]] == sent[1][1]
    assert "bWU6cGFzc3dvcmQ=" not in base64.b64decode(answer.json()["body"]).decode()


async def test_a_refused_key_is_said_without_it(bench: Bench, caplog: pytest.LogCaptureFixture) -> None:
    bench.api.key = "another"

    refused = await bench.use("listNotes", {})

    assert (refused.status_code, refused.json()["refusal"]) == (409, "key_refused")
    assert KEY not in refused.text + caplog.text
    # An MCP client's request can't be made to go there either
    raw = {"user": str(USER), "connection": bench.connection, "method": "POST", "url": BASE, "body": "e30="}
    assert (await bench.http.post("/mcp/stream", json=raw)).json() == {"error": "wrong_connection"}
