"""
Copies to the bucket that keep failing (tech §2.8): one card for all of them, and a bucket that hangs is a failure too.
"""

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from httpx2 import Response

from jess.commands.backups import off_site as routine
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.first_backup import first_backup_pass
from jess.worker.main import run_worker
from jess_secrets import off_site as off_site_module
from shared.secrets_contract import CopyProblem
from tests.conftest import ScratchDatabase
from tests.fake_bucket import refusal
from tests.test_off_site import USER, Jess, Server, jess, server  # noqa: F401 - two fixtures


async def test_ten_failed_copies_in_a_row_give_one_card_whatever_stops_them(
    jess: Jess,  # noqa: F811
    settings: JessSettings,
    database: Database,
    migrated_database: ScratchDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(routine, "SecretsClient", lambda _: jess.client())
    assert (await jess.set_up()).is_success
    await first_backup_pass(database, datetime.now(UTC))
    await run_worker(settings, wait=False, install_signal_handlers=False)

    async def copy() -> list[dict[str, Any]]:
        with migrated_database.owner_connection() as connection:
            connection.execute("UPDATE wakes SET due_at = now()")
        await run_worker(settings, wait=False, install_signal_handlers=False)
        inbox = (await jess.api.get("/api/decisions")).json()
        return inbox["today"] + inbox["this_week"] + inbox["no_rush"]

    jess.server.write_settled("db/wal_005/02.zst", "more")
    counts, cards = [], []
    for attempt in range(10):
        jess.server.bucket.refuses["PUT"] = Response(503) if attempt % 2 else refusal(403, "AccessDenied")
        cards = await copy()
        counts.append(len(cards))

    assert counts == [0] + [1] * 9
    payload, beside = cards[0]["payload"], cards[0]["beside"]
    assert payload["title"] == "Backups to your bucket failed twice"
    assert [option["key"] for option in payload["options"]] == ["try_now", "replace_key"]
    assert "you'd lose what changed since " in payload["line"]
    assert (beside["tries"], beside["last_worked_at"] is not None) == (10, True)
    assert "PUT jess-backups/jess/db/wal_005/02.zst 503" in beside["work"]

    del jess.server.bucket.refuses["PUT"]
    assert await copy() == []


async def test_a_bucket_that_hangs_is_a_failure_while_it_is_tried_again(
    server: Server,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A request gives up long after the copy's answer: what stopped the last copy still shows."""
    server.bucket.refuses["PUT"] = Response(503)
    await server.off_site.copy(USER)
    monkeypatch.setattr(off_site_module, "WAIT_SECONDS", 0.05)

    async def hang(_: httpx2.Request) -> Response:
        await asyncio.Event().wait()
        raise AssertionError

    server.client = httpx2.AsyncClient(transport=httpx2.MockTransport(hang))
    hanging = server.restarted()
    trying = await hanging.copy(USER)
    await hanging.stop()

    assert (trying.copying, trying.problem) == (True, CopyProblem.NO_ANSWER)
