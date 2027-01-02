"""
Old backups in your bucket (tech §2.8): what a cleanup may delete, and that only a yes to its card deletes anything.

The rules of `secrets` alone, on a bucket in memory, then the size watch, its card and its job with the real service.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from httpx2 import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute, undo
from jess.commands.backups import cleanup, size_watch
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ApproveAnswer
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretNotFoundError, SecretsUnavailableError
from jess.commands.undo import ChangedSinceError
from jess.db.database import Database
from jess.db.models import BackupCleanup
from jess.settings import JessSettings
from jess.worker.main import run_worker
from jess_secrets.cleanup import old_backups
from jess_secrets.s3 import Stored
from shared.secrets_contract import Cleanup
from tests.conftest import ScratchDatabase, write_headers
from tests.fake_bucket import FakeBucket, refusal
from tests.test_off_site import Jess, jess  # noqa: F401 - a fixture

GB = 1_000_000_000
NOW = datetime.now(UTC)
CUT = NOW - timedelta(days=31)


def full(segment: int, days: int) -> dict[str, int]:
    """A whole full backup that starts at this segment of the log, this many days old."""
    name = f"db/basebackups_005/base_00000001{segment:016X}"
    return {f"{name}/part_1.tar.zst": days, f"{name}_backup_stop_sentinel.json": days}


def change(segment: int, days: int, timeline: int = 1) -> dict[str, int]:
    return {f"db/wal_005/{timeline:08X}{segment:016X}.zst": days}


def night(part: str, days: int) -> dict[str, int]:
    folder, suffix = {"vault": ("vault", "db"), "heartbeat": ("vault", "json"), "data": ("data", "bundle")}[part]
    return {f"{folder}/{part}-{NOW - timedelta(days=days):%Y-%m-%d}.{suffix}": days}


OLD = full(1, 60) | change(1, 60) | change(5, 50) | night("vault", 60) | night("heartbeat", 60) | night("data", 60)
# The last ones before the moment, which it is restored from, and what came since
KEPT = (
    full(8, 40)
    | change(8, 40)
    | change(9, 35)
    | night("vault", 40)
    | night("heartbeat", 40)
    | night("data", 40)
    | full(20, 2)
    | change(20, 2)
)


@pytest.mark.parametrize(
    ("held", "goes"),
    [
        (OLD | KEPT, set(OLD)),
        # Backups that stopped long ago: the last whole one stays, with every change since
        (OLD, set()),
        (full(1, 90) | full(8, 80) | change(1, 90) | change(8, 80), set(full(1, 90) | change(1, 90))),
        # A full backup never finished isn't one to count on
        (
            {"db/basebackups_005/base_000000010000000000000009/part_1.tar.zst": 40} | full(8, 41) | change(8, 41),
            {"db/basebackups_005/base_000000010000000000000009/part_1.tar.zst"},
        ),
        # With no full backup at all, no change is known to be of no use
        (change(1, 60), set()),
        # After a restore, the log goes on under another timeline
        (full(8, 40) | change(9, 40, timeline=2) | change(7, 40, timeline=2), set(change(7, 40, timeline=2))),
        # What isn't named as a backup is left alone, and so is a file you added or one of a project, however old
        ({"db/wal_005/00000002.history.zst": 90, "setup-test/1": 90, "photos/vault-1.db": 90}, set()),
        (OLD | KEPT | {f"sources/{'a' * 64}": 90, f"data/lfs/{'a' * 64}": 90}, set(OLD)),
    ],
)
def test_only_what_no_moment_kept_needs_goes(held: dict[str, int], goes: set[str]) -> None:
    objects = [Stored(f"jess/{path}", 10, NOW - timedelta(days=days)) for path, days in held.items()]

    going = [file for backup in old_backups(objects, CUT) for file in [*backup.files, *backup.ending]]

    assert {file.key.removeprefix("jess/") for file in going} == goes


@pytest.mark.parametrize(
    ("today", "months", "day"),
    [
        ("2026-12-23T12:00", 1, "2026-11-23"),
        ("2026-12-31T12:00", 3, "2026-09-30"),
        # A month of 28 days would reach what the bucket still locks
        ("2027-03-10T12:00", 1, "2027-02-08"),
        # Already the next day at home
        ("2026-12-23T23:30", 12, "2025-12-24"),
    ],
)
def test_a_month_is_never_shorter_than_the_lock(today: str, months: int, day: str) -> None:
    now = datetime.fromisoformat(today).replace(tzinfo=UTC)

    before = size_watch.keeps_from(now, months, ZoneInfo("Europe/Paris"))

    assert f"{before:%Y-%m-%dT%H:%M}" == f"{day}T00:00"


async def now(_: AsyncSession) -> datetime:
    """The size watch's clock: the moment the backups' ages count from, even when midnight passes during the tests."""
    return NOW


class Watch:
    """A bucket with old backups, its size as the copy says it, and the card about them."""

    def __init__(self, server: Jess, database: Database, settings: JessSettings, user_id: UUID) -> None:
        self.database, self.settings, self.user_id = database, settings, user_id
        self.api: AsyncClient = server.api
        self.secrets: SecretsClient = server.app.state.secrets
        self.bucket: FakeBucket = server.server.bucket

    async def look(self, gigabytes: float) -> list[dict[str, Any]]:
        """The size watch, as after a copy that left this much there. The cards then open."""
        view = (await self.secrets.bucket(self.user_id)).model_copy(update={"size_bytes": round(gigabytes * GB)})
        async with self.database.transaction(user_id=self.user_id) as session:
            await size_watch.watch_size(session, self.secrets, view)
        return await self.cards()

    async def cards(self) -> list[dict[str, Any]]:
        inbox = (await self.api.get("/api/decisions")).json()
        assert inbox["today"] == inbox["no_rush"] == []
        return inbox["this_week"]

    async def answer(self, card: dict[str, Any], *, approved: bool) -> UUID:
        async with self.database.transaction(user_id=self.user_id) as session:
            answer = AnswerDecision(
                decision_id=card["id"], version=card["version"], answer=ApproveAnswer(approved=approved)
            )
            change_set_id = (await execute(session, answer, actor=Actor.YOU)).change_set_id
        assert change_set_id is not None
        return change_set_id

    async def undo(self, change_set_id: UUID) -> None:
        async with self.database.transaction(user_id=self.user_id) as session:
            await undo(session, change_set_id, actor=Actor.YOU)

    async def work(self, database: ScratchDatabase) -> None:
        """The worker, once the 10 seconds of Undo have passed."""
        with database.owner_connection() as connection:
            connection.execute(
                "UPDATE procrastinate_jobs SET scheduled_at = now() WHERE task_name = 'backups.delete_old'"
            )
        for _ in range(2):  # it marks the cleanup running, then deletes
            await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def states(self) -> list[str]:
        async with self.database.transaction(user_id=self.user_id) as session:
            return list((await session.execute(select(BackupCleanup.state).order_by(BackupCleanup.id))).scalars())


@pytest.fixture
async def watch(
    jess: Jess,  # noqa: F811
    database: Database,
    settings: JessSettings,
    user_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> Watch:
    monkeypatch.setattr(cleanup, "SecretsClient", lambda _: jess.client())
    monkeypatch.setattr(size_watch, "database_now", now)
    assert (await jess.set_up()).is_success
    for path, days in (OLD | KEPT).items():
        jess.server.bucket.hold(path, NOW - timedelta(days=days))
    return Watch(jess, database, settings, user_id)


def facts(card: dict[str, Any]) -> dict[str, str]:
    return {fact["label"]: fact["value"] for fact in card["payload"]["facts"]}


async def test_near_the_limit_a_yes_deletes_the_old_backups_and_nothing_goes_before_it(
    watch: Watch, migrated_database: ScratchDatabase
) -> None:
    await watch.secrets.copy_to_bucket(watch.user_id)  # it notes how far back the bucket goes
    held = watch.bucket.paths
    assert await watch.look(4.4) == []

    (card,) = await watch.look(4.6)
    cut = size_watch.keeps_from(NOW, 1, ZoneInfo("UTC"))
    assert facts(card) == {
        "Bucket": "jess-backups",
        "Deletes": f"Backups before {cut:%d/%m/%y}, 6 of them",
        "Frees": "0 MB",
        "Keeps": "The last month. Change it to keep more if something looked wrong lately",
        "Uses now": "4.6 GB of your 5 GB limit",
    }
    assert (card["beside"]["ask_again_bytes"], card["beside"]["months"]) == (5 * GB, 1)
    await watch.work(migrated_database)
    assert watch.bucket.paths == held

    watch.bucket.may_delete = True
    yes = await watch.answer(card, approved=True)
    await watch.work(migrated_database)

    assert watch.bucket.paths == held - set(OLD)
    assert await watch.states() == ["done"]
    # Going back is offered from the oldest full backup left, no longer from the one deleted
    assert (await watch.secrets.bucket(watch.user_id)).since == (NOW - timedelta(days=40)).replace(microsecond=0)
    with pytest.raises(ChangedSinceError):
        await watch.undo(yes)


async def test_a_yes_undone_in_time_deletes_nothing(watch: Watch, migrated_database: ScratchDatabase) -> None:
    (card,) = await watch.look(4.6)
    await watch.undo(await watch.answer(card, approved=True))
    await watch.work(migrated_database)

    assert await watch.states() == []
    assert [open_card["id"] for open_card in await watch.cards()] == [card["id"]]


async def test_a_no_holds_until_the_next_tenth_and_the_card_goes_with_its_reason(watch: Watch) -> None:
    (card,) = await watch.look(4.6)
    assert [again["version"] for again in await watch.look(4.8)] == [card["version"]]  # the same card, unchanged
    await watch.answer(card, approved=False)

    assert await watch.look(4.9) == []
    assert len(await watch.look(5.0)) == 1
    assert await watch.look(3.0) == []


async def test_change_it_keeps_more_and_still_asks(watch: Watch) -> None:
    (card,) = await watch.look(4.6)
    path = f"/api/backups/cleanup/{card['id']}/keep"

    async def keep(months: int, version: int) -> Response:
        return await watch.api.post(path, headers=write_headers(), json={"version": version, "months": months})

    watch.bucket.hold("vault/vault-2020-01-01.db", NOW - timedelta(days=2000))
    watch.bucket.hold("vault/vault-2020-01-02.db", NOW - timedelta(days=1999))
    assert (await keep(12, card["version"])).is_success
    (changed,) = await watch.cards()

    assert facts(changed)["Keeps"].startswith("The last 12 months.")
    assert facts(changed)["Deletes"].endswith(", 1 of them")
    # A yes to the card as it was before is refused, and what it can't widen to changes nothing
    assert (await keep(6, card["version"])).json()["error"] == "stale_decision"
    del watch.bucket.objects["jess/vault/vault-2020-01-01.db"]
    assert (await keep(12, changed["version"])).json()["error"] == "nothing_to_delete"


async def test_a_cleanup_the_bucket_refuses_asks_again_saying_why(
    watch: Watch, migrated_database: ScratchDatabase
) -> None:
    (card,) = await watch.look(4.6)
    watch.bucket.may_delete = True
    watch.bucket.refuses["DELETE"] = refusal(403, "AccessDenied")
    await watch.answer(card, approved=True)
    await watch.work(migrated_database)

    (again,) = await watch.cards()
    assert again["id"] != card["id"]
    assert "the bucket refused" in again["payload"]["warning"]
    assert await watch.states() == ["failed"]


async def test_secrets_refuses_what_the_lock_may_hold_and_another_bucket(watch: Watch) -> None:
    bucket = await watch.secrets.bucket(watch.user_id)
    asked = Cleanup(user=watch.user_id, secret_id=bucket.secret_id, before=CUT)
    recent = asked.model_copy(update={"before": NOW - timedelta(days=29)})
    other = asked.model_copy(update={"secret_id": watch.user_id})

    for call in (watch.secrets.old_backups, watch.secrets.delete_old_backups):
        with pytest.raises(SecretsUnavailableError):
            await call(recent)
        with pytest.raises(SecretNotFoundError):
            await call(other)
