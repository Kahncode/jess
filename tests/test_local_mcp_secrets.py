"""What `secrets` holds a server of the sandbox to, whatever `jess` asks (tech §1.4, §5.2)."""

from pathlib import Path
from typing import Any

import pytest

from tests.fake_mcp import FakeMcp
from tests.mcp_bench import USER, McpBench, claim, open_vault
from tests.secrets_service import details

HOST, OTHER = "api.example.com", "other.example.org"


@pytest.fixture
def bench(tmp_path: Path) -> McpBench:
    return McpBench(open_vault(tmp_path), FakeMcp())


def key_of(bench: McpBench, connection: str | None = None) -> dict[str, Any]:
    about = details(connection or bench.connection, allowed_hosts=[HOST], standalone=False)
    secret_id = bench.vault.store(user=USER, details=about, value="invented")
    return {"secret_id": str(secret_id), "variable": "LEDGER_KEY", "purpose": "To use Ledger"}


async def test_its_key_goes_to_the_hosts_you_accepted_and_to_no_other(bench: McpBench) -> None:
    key = key_of(bench)
    for hosts in ([HOST, OTHER], [OTHER], []):
        assert (await bench.keep("local", address=None, hosts=hosts, keys=[key])).status_code == 204
        [held] = [bench.vault.use(key["secret_id"], user=USER, connection=bench.connection)]
        assert (held.value, held.allowed_hosts) == ("invented", frozenset(hosts))


@pytest.mark.parametrize("host", ["secrets", "postgres.internal", "127.0.0.1", "jess.example.ts.net"])
async def test_a_host_that_is_not_on_the_web_is_refused(bench: McpBench, host: str) -> None:
    refused = await bench.keep("local", address=None, hosts=[host], keys=[key_of(bench)])
    assert refused.is_client_error


async def test_the_key_of_another_connection_is_not_moved(bench: McpBench) -> None:
    key = key_of(bench, "mcp:another")
    assert (await bench.keep("local", address=None, hosts=[OTHER], keys=[key])).is_client_error
    assert bench.vault.use(key["secret_id"], user=USER, connection="mcp:another").allowed_hosts == {HOST}


async def test_each_use_of_it_is_allowed_as_one_on_the_web_is(bench: McpBench) -> None:
    """A read that was picked, and an action by your yes, once."""
    assert (await bench.keep("local", address=None)).status_code == 204
    note = {"text": "Call the plumber"}

    async def may(name: str, arguments: dict[str, Any], **given: Any) -> bool:  # noqa: ANN401
        use = {"user": str(USER), "connection": bench.connection, "name": name, "arguments": arguments}
        return (await bench.http.post("/mcp/uses", json=use | given)).status_code == 204

    assert await may("find_notes", {"words": "milk"})
    assert not await may("delete_all", {})
    assert not await may("add_note", note)
    allowed = await bench.grant(claim("add_note", note))
    assert not await may("add_note", {"text": "Something else"}, effect=allowed)
    assert await may("add_note", note, effect=allowed)
    assert not await may("add_note", note, effect=allowed)
    # And nothing of it goes by the road of those on the web
    assert (await bench.call("find_notes", {"words": "milk"})).is_client_error
