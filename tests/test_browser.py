"""The browser in the sandbox, from Jess's side (tech §5.5): which addresses it may use, and how they are allowed."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.browser import local
from jess.browser.hosts import MOST_PARTS, Is, what_is
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.jobs import Work
from jess.sandbox.client import Ended, OnMessage, Program
from shared.sandbox_frames import Reason
from tests.agent_run import agent_run
from tests.effect_desk import effect_desk


@pytest.mark.parametrize(
    ("host", "whole", "expected"),
    [
        ("forms.example.com", True, Is.SITE),
        ("pay.example.com", True, Is.SITE),
        ("desk.example.net", True, Is.SITE),
        ("cdn.example.org", False, Is.PART),
        ("cdn.example.org", True, Is.NO),
        ("forms.example.com:8443", True, Is.NO),
        # Another's site at the same host of sites
        ("evil.github.io", True, Is.NO),
        ("10.0.0.1", False, Is.NO),
        ("169.254.169.254:80", False, Is.NO),
        ("localhost:80", False, Is.NO),
        ("postgres", False, Is.NO),
    ],
)
def test_which_addresses_an_action_may_use(host: str, whole: bool, expected: Is) -> None:  # noqa: FBT001
    sites = ("forms.example.com", "desk.example.net", "ada.github.io")
    assert what_is(host, sites, 0, whole=whole) is expected


def test_the_parts_of_a_page_have_a_limit() -> None:
    assert what_is("cdn.example.org", (), MOST_PARTS, whole=False) is Is.NO


async def test_the_parts_of_a_page_are_allowed_together(
    database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page with many would otherwise be out of time before its last one."""
    desk = await effect_desk(Work(database, user_id), tmp_path)
    hosts = [f"cdn{each}.example.org" for each in range(3)]
    # None of them is allowed before all are asked for
    together = asyncio.Barrier(len(hosts))
    answers: list[object] = []

    async def widen(*_: object) -> None:
        await together.wait()

    async def page(_: Program, *, on_message: OnMessage, says: AsyncIterator[bytes], **__: object) -> Ended:
        for host in hosts:
            assert await on_message(json.dumps({"asks": host, "whole": False, "key": host}).encode()) is None
        answers.extend([json.loads(await anext(says)) for _ in hosts])
        await on_message(b'{"ready": true}')
        return Ended(Reason.FINISHED, 0, b"", b"", {})

    monkeypatch.setattr(local, "run_program", page)
    monkeypatch.setattr(local, "_PROXY_KNOWS_AFTER", 0)
    monkeypatch.setattr(SecretsClient, "widen_egress", widen)
    async with agent_run(desk.work, desk.client) as held, asyncio.timeout(10):
        browser = local.LocalBrowser(held, ["forms.example.com"])
        await browser.start(Program(("python3",)))
        await browser.stop()
    assert sorted(answers, key=str) == [{"key": host, "is": "part"} for host in hosts]
