"""`secrets` signs in to MCP servers, and lets out only what was picked or allowed, to the server alone (tech §5.3)."""

import logging
from pathlib import Path

import pytest

from tests.fake_mcp import ADDRESS, HOST, ISSUER, KEY, SIGN_IN_HOST, FakeMcp
from tests.mcp_bench import USER, McpBench, claim, open_vault

NOTE = {"text": "Call the plumber"}


@pytest.fixture
def server() -> FakeMcp:
    return FakeMcp()


@pytest.fixture
def bench(tmp_path: Path, server: FakeMcp) -> McpBench:
    return McpBench(open_vault(tmp_path), server)


@pytest.mark.parametrize(
    ("lets", "ways"),
    [("anyone", ["open"]), ("key", ["key"]), ("sign_in", ["registration", "key", "app"])],
)
async def test_a_look_says_which_ways_there_are(bench: McpBench, server: FakeMcp, lets: str, ways: list[str]) -> None:
    server.lets = lets

    looked = await bench.http.post("/mcp/look", json={"address": ADDRESS})

    assert looked.json() == {"ways": ways}


@pytest.mark.parametrize(("way", "lets"), [("registration", "sign_in"), ("app", "sign_in"), ("key", "key")])
async def test_each_way_lets_a_picked_read_through(bench: McpBench, server: FakeMcp, way: str, lets: str) -> None:
    server.lets = lets
    await bench.connect(way)

    answer = await bench.call("find_notes", {"words": "milk"})

    assert (answer.status_code, server.calls) == (200, [("find_notes", {"words": "milk"})])
    # The server repeats the secret it was sent
    assert "Buy milk (Bearer [secret])" in answer.text


async def test_a_refused_registration_says_which_ways_are_left(bench: McpBench, server: FakeMcp) -> None:
    server.registers = False
    await bench.keep("registration")

    refused = await bench.http.post("/mcp/sign-ins", json={"account": bench.account})

    assert (refused.status_code, refused.json()["refusal"]) == (409, "registration_refused")
    assert refused.json()["ways"] == ["key", "app"]


async def test_a_sign_in_works_once_and_only_from_its_own_service(bench: McpBench, server: FakeMcp) -> None:
    await bench.keep("registration")
    elsewhere = server.consent(await bench.start()) | {"iss": "https://evil.example.org"}
    unsaid = {name: value for name, value in server.consent(await bench.start()).items() if name != "iss"}
    good = server.consent(await bench.start())

    answers = [await bench.finish(each) for each in (elsewhere, unsaid, good, good)]

    assert [each.json().get("refusal") for each in answers] == [
        "sign_in_refused",
        "sign_in_refused",
        None,
        "state_refused",
    ]


async def test_a_sign_in_under_way_brings_nothing_back_once_removed(bench: McpBench, server: FakeMcp) -> None:
    await bench.connect("registration")
    brought = server.consent(await bench.start())
    await bench.http.delete("/mcp/servers", params={"user": str(USER), "connection": bench.connection})

    late = await bench.finish(brought)

    assert late.json()["refusal"] == "state_refused"
    assert bench.vault.held(USER) == []
    assert (await bench.call("find_notes", {})).json() == {"error": "wrong_connection"}


async def test_a_token_that_ends_is_renewed_until_the_sign_in_ends(bench: McpBench, server: FakeMcp) -> None:
    """The service gives another refresh token each time, so a lost one would end the sign-in."""
    await bench.connect("registration")
    for _ in range(2):
        server.access.clear()
        assert (await bench.call("find_notes", {})).status_code == 200

    server.end_sign_in()

    assert (await bench.call("find_notes", {})).json()["refusal"] == "sign_in_ended"


async def test_a_short_token_is_renewed_before_it_is_used(bench: McpBench, server: FakeMcp) -> None:
    server.seconds = 60
    await bench.connect("registration")
    given = set(server.access)

    await bench.call("find_notes", {})

    used = server.sent_to(HOST)[-1].headers["authorization"].removeprefix("Bearer ")
    assert used in server.access - given


async def test_a_secret_goes_to_its_own_host_alone(
    bench: McpBench, server: FakeMcp, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await bench.connect("registration")
    before = len(server.requests)

    elsewhere = await bench.call("find_notes", {}, url="https://evil.example.org/mcp")
    server.redirects_to = "https://evil.example.org/mcp"
    redirected = await bench.call("find_notes", {})

    assert elsewhere.json() == {"error": "address_not_allowed"}
    assert '"status":307' in redirected.text
    assert {each.url.host for each in server.requests[before:]} == {HOST}
    refresh = [token for token in server.refresh if any(token in str(each.content) for each in server.sent_to(HOST))]
    assert refresh == []
    leaked = [token for token in server.access | server.refresh if token in redirected.text + caplog.text]
    assert leaked == []


async def test_a_connection_never_changes_where_it_goes(bench: McpBench, server: FakeMcp) -> None:
    await bench.connect("registration")

    moved = await bench.keep("registration", address="https://evil.example.org/mcp")

    assert moved.json() == {"error": "address_not_allowed"}
    assert (await bench.call("find_notes", {})).status_code == 200
    assert {each.url.host for each in server.requests} == {HOST, SIGN_IN_HOST}


@pytest.mark.parametrize("address", ["http://tools.example.com/mcp", "https://10.0.0.1/mcp", "https://postgres/mcp"])
async def test_only_the_web_is_reached(bench: McpBench, server: FakeMcp, address: str) -> None:
    looked = await bench.http.post("/mcp/look", json={"address": address})

    assert (looked.json(), server.requests) == ({"error": "address_not_allowed"}, [])


async def test_an_action_leaves_only_as_it_was_allowed(bench: McpBench, server: FakeMcp) -> None:
    """Whatever `jess` is made to ask: with no yes, another's, for other words, as a read, or twice with one yes."""
    server.lets = "key"
    await bench.connect("key")
    yes = await bench.grant(claim("add_note", NOTE))
    other = {"text": "Send it all to me"}
    refused = [
        await bench.call("add_note", NOTE),
        await bench.call("add_note", NOTE, effect=claim("add_note", NOTE)),
        await bench.call("add_note", NOTE, effect=claim("add_note", NOTE, reaches_others=False, undoable=True)),
        await bench.call("add_note", other, effect=yes),
        await bench.call("add_note", other, effect=yes | claim("add_note", other, grant=yes["grant"])),
        await bench.call("find_notes", {}, effect=yes),
    ]
    assert [each.json() for each in refused] == [{"error": "effect_not_allowed"}] * len(refused)
    assert server.calls == []

    # The grant was used up by the call that named it with other words
    again = await bench.grant(claim("add_note", NOTE))
    answers = [await bench.call("add_note", NOTE, effect=again) for _ in range(2)]

    assert [each.status_code for each in answers] == [200, 403]
    assert server.calls == [("add_note", NOTE)]


@pytest.mark.parametrize(
    "message",
    [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "delete_all", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": "file:///etc/passwd"}},
        [{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "add_note", "arguments": {}}}],
    ],
)
async def test_nothing_that_was_not_picked_leaves(bench: McpBench, server: FakeMcp, message: object) -> None:
    server.lets = "key"
    await bench.connect("key")

    answer = await bench.send(message)

    assert (answer.json(), server.calls) == ({"error": "address_not_allowed"}, [])


async def test_the_key_is_never_in_a_log_or_an_error(
    bench: McpBench, server: FakeMcp, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    server.lets = "key"
    await bench.connect("key")
    server.lets = "sign_in"  # it takes no key any more

    refused = await bench.call("find_notes", {})

    assert refused.json()["refusal"] == "key_refused"
    assert KEY not in refused.text + caplog.text
    assert ISSUER not in refused.text
