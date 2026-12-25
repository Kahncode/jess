"""
The outside heartbeat (tech §1.15, D63, D82): no sign while a check fails, and none anywhere but at your addresses.

Jess's API and its worker's pass with the real `secrets` service, and an invented heartbeat service outside.
"""

import json
import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import text

from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.db.database import Database
from jess.settings import JessSettings, SecretsSettings
from jess.worker.heartbeat import WorkerStaleError, heartbeat_pass
from jess.worker.secret_events import record_pass
from jess_secrets.bucket import save_bucket
from jess_secrets.crypto import new_key
from jess_secrets.fetch import Asked, fetch
from jess_secrets.heartbeat import FILE
from jess_secrets.key_file import read_key
from shared.secrets_contract import Bucket
from tests.fake_bucket import BUCKET
from tests.heartbeat_bench import ADDRESSES, ALIVE, BACKUPS, HOST, STALE_AFTER, Jess, heartbeat_jess
from tests.secrets_service import TOKEN


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Jess]:
    async with heartbeat_jess(settings, database, user_id, tmp_path) as jess:
        yield jess


async def _add_bucket(jess: Jess) -> None:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(jess.outside.bucket))
    await save_bucket(jess.vault, client, jess.user, BUCKET.model_dump_json())


async def test_each_sign_goes_to_its_own_check_and_none_to_activity(jess: Jess) -> None:
    await _add_bucket(jess)
    await jess.beat()
    await jess.client.copy_to_bucket(jess.user)
    assert (jess.outside.pings, await jess.heartbeat()) == ([], None)  # none is set up

    assert (await jess.set_up()).status_code == 200
    assert sorted(jess.outside.pings) == [ALIVE, BACKUPS]
    before = await jess.heartbeat()
    assert before is not None
    assert before["addresses"] == ADDRESSES.model_dump()
    await record_pass(jess.database, jess.client)
    activity, sent = await jess.activity(), len(jess.outside.bucket.objects)
    jess.outside.pings.clear()

    await jess.beat()
    after = await jess.heartbeat()
    assert after is not None
    assert jess.outside.pings == [ALIVE]
    assert (after["alive_at"] != before["alive_at"], after["backups_at"]) == (True, before["backups_at"])

    new = jess.folder / "backups" / "new.db"
    new.write_bytes(b"a backup")
    _age(new)
    await jess.client.copy_to_bucket(jess.user)
    assert (jess.outside.pings, len(jess.outside.bucket.objects)) == ([ALIVE, BACKUPS], sent + 1)
    assert (await jess.heartbeat() or {})["backups_at"] != before["backups_at"]
    await record_pass(jess.database, jess.client)
    assert await jess.activity() == activity
    # The bucket's key alone: the heartbeat is no secret, and a copy is a use all the same
    (key,) = (await jess.api.get("/api/secrets")).json()
    assert (key["kind"], key["last_used_at"] is not None) == ("bucket_key", True)


def _age(path: Path) -> None:
    """Written long enough ago to be copied."""
    then = path.stat().st_mtime - 3600
    os.utime(path, (then, then))


async def test_a_request_for_a_ping_can_not_choose_where_it_goes(jess: Jess) -> None:
    """Security: a compromised `jess` can ask for a ping, and nothing it sends with that names an address."""
    await jess.set_up()
    jess.outside.pings.clear()
    elsewhere = "https://evil.example/taken"
    names = ("url", "address", "addresses", "host", "alive", "backups", "sign", "user")
    headers = {"Authorization": f"Bearer {TOKEN}", "X-Forwarded-Host": "evil.example", "Location": elsewhere}

    async with AsyncClient(transport=ASGITransport(jess.secrets), base_url="http://secrets") as client:
        body: dict[str, str] = dict.fromkeys(names, elsewhere)
        asked = await client.post("/heartbeat/alive", params=body, headers=headers, json=body)

    # `Outside` fails on a request to any other host
    assert (asked.status_code, jess.outside.pings) == (204, [ALIVE])
    assert (await jess.heartbeat() or {})["addresses"] == ADDRESSES.model_dump()


def _no_vault() -> tuple[Bucket, bytes | None]:
    pytest.fail("a new server has no vault yet")


async def test_after_a_restore_on_a_new_server_the_pings_go_on(jess: Jess) -> None:
    await _add_bucket(jess)
    await jess.set_up()
    await jess.client.back_up()
    for path in (jess.folder / "backups" / "vault").iterdir():
        _age(path)
    await jess.client.copy_to_bucket(jess.user)
    objects = jess.outside.bucket.objects
    objects["jess/data/data-2026-12-22.bundle"] = b"files"
    ending = {"FinishTime": "2026-12-22T02:00:00Z", "FinishLSN": 1}
    objects["jess/db/basebackups_005/base_000000010000000000000002_backup_stop_sentinel.json"] = json.dumps(
        ending
    ).encode()
    to = jess.folder / "new server"
    to.mkdir()
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(jess.outside)) as client:
        await fetch(Asked(kit=jess.vault.write_kit("")), to, client, _no_vault)
    jess.outside.pings.clear()

    key = read_key(to / "master.key")
    assert key is not None
    jess.start_secrets(to.name, key)
    await jess.beat()

    assert jess.outside.pings == [ALIVE]


@pytest.mark.parametrize(
    "tick", ["DELETE FROM worker_ticks", "UPDATE worker_ticks SET ticked_at = now() - interval '61 s'"]
)
async def test_no_sign_goes_out_while_the_worker_does_not_tick(jess: Jess, tick: str) -> None:
    await jess.set_up()
    jess.outside.pings.clear()
    async with jess.database.transaction() as session:
        await session.execute(text(tick))

    with pytest.raises(WorkerStaleError):
        await jess.beat()

    assert jess.outside.pings == []


async def test_no_sign_goes_out_while_the_database_or_secrets_does_not_answer(
    jess: Jess, settings: JessSettings
) -> None:
    await jess.set_up()
    jess.outside.pings.clear()
    nowhere = settings.database.model_copy(update={"url": "postgresql://jess@127.0.0.1:1/jess"})
    database = Database(type(nowhere).model_validate(nowhere.model_dump()))
    with pytest.raises(Exception, match="connection"):
        await heartbeat_pass(database, jess.client, STALE_AFTER)
    await database.close()
    with pytest.raises(SecretsUnavailableError):
        await jess.beat(SecretsClient(SecretsSettings()))
    jess.start_secrets("vault é", new_key())  # the wrong key
    with pytest.raises(VaultCannotOpenError):
        await jess.beat()

    assert jess.outside.pings == []


async def test_a_copy_that_fails_sends_no_sign_and_a_sign_that_fails_leaves_the_copy(jess: Jess) -> None:
    await _add_bucket(jess)
    await jess.set_up()
    jess.outside.pings.clear()
    (jess.folder / "backups").rename(jess.folder / "elsewhere")
    assert (await jess.client.copy_to_bucket(jess.user)).problem is not None
    assert jess.outside.pings == []

    (jess.folder / "elsewhere").rename(jess.folder / "backups")
    jess.outside.answers[BACKUPS] = lambda: Response(503)
    last = await jess.heartbeat()
    copied = await jess.client.copy_to_bucket(jess.user)

    assert (copied.problem, copied.copied_at is not None, jess.outside.pings) == (None, True, [BACKUPS])
    assert await jess.heartbeat() == last


def _down() -> Response:
    raise httpx2.ConnectError(ADDRESSES.backups)


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (_down, "no_answer"),
        (lambda: Response(503), "no_answer"),
        (lambda: Response(404), "no_check"),
        (lambda: Response(200, text="OK (not found)"), "no_check"),
        (lambda: Response(302, headers={"Location": ADDRESSES.alive}), "no_answer"),
    ],
    ids=["down", "failing", "404", "not-found", "redirect"],
)
async def test_addresses_a_test_sign_does_not_reach_are_not_saved(
    jess: Jess, answer: Callable[[], Response], problem: str
) -> None:
    jess.outside.answers[BACKUPS] = answer

    refused = await jess.set_up()

    assert (refused.status_code, refused.json()["error"]) == (422, "heartbeat_refused")
    assert refused.json()["test"] == {"alive": None, "backups": problem}
    assert await jess.heartbeat() is None


@pytest.mark.parametrize(
    ("backups", "error"),
    [
        (ADDRESSES.alive, "heartbeat_refused"),
        (f"http://{HOST}/{BACKUPS}", "invalid_value"),
        (f"https://user@{HOST}/{BACKUPS}", "invalid_value"),
        ("not-an-address", "invalid_value"),
    ],
)
async def test_one_check_for_both_or_an_address_not_https_is_refused(jess: Jess, backups: str, error: str) -> None:
    refused = await jess.set_up(backups)

    assert (refused.status_code, refused.json()["error"]) == (422, error)
    assert await jess.heartbeat() is None


async def test_new_addresses_take_the_place_of_the_old_and_outlive_the_vault(jess: Jess) -> None:
    await jess.set_up()
    another = f"https://{HOST}/another-7a3b"
    assert (await jess.set_up(another)).status_code == 200
    (jess.vault.path.parent / "vault.db").unlink()

    jess.start_secrets("vault é", new_key())

    assert (await jess.heartbeat() or {})["addresses"] == {"alive": ADDRESSES.alive, "backups": another}


async def test_a_damaged_file_sends_no_sign_until_the_addresses_are_typed_again(jess: Jess) -> None:
    await jess.set_up()
    (jess.vault.path.parent / FILE).write_bytes(b"{")
    jess.outside.pings.clear()

    await jess.beat()
    assert (jess.outside.pings, await jess.heartbeat()) == ([], None)

    await jess.set_up()
    assert await jess.heartbeat() is not None
