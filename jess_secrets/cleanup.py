"""
Deleting old backups in your bucket, after your yes (tech §2.8): what may go, and doing it.

`jess` asks for it with a moment: the backups from before it go. Three rules hold here, whatever is asked:

- **Nothing younger than the bucket's lock** (`LOCK_DAYS`): a later moment is refused.
- **What is kept can be restored.** The moment itself is reached from the last full backup before it, and the changes
  since that one: they stay, as do the vault's and the data's last ones before it. So backups that stopped long ago
  never all go.
- **Only what is known goes:** a file that isn't named as a backup is left where it is. So are the files you added
  (`sources/`) and the large files of your projects (`data/lfs/`): one sent long ago may still be in use. They count in
  the bucket's size.
"""

import asyncio
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx2
from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool

from jess_secrets.bucket import CONNECTION, SavedBucket, read_bucket
from jess_secrets.errors import NoAnswerError, SecretNotFoundError, TooRecentError
from jess_secrets.off_site import WAIT_SECONDS, oldest_full, problem_of, state_of
from jess_secrets.s3 import BACKUPS_PREFIX, S3, S3Error, Stored
from jess_secrets.vault import Vault
from shared.core.logging import get_logger
from shared.secrets_contract import LOCK_DAYS, Cleanup, CleanupView, CopyProblem, OldBackups

# As wal-g names them: a full backup by the segment of the log it starts at, a change by its segment. The first 8
# characters are the timeline, which a restore changes
_FULL = re.compile(r"db/basebackups_005/base_(?P<name>[0-9A-F]{24})(?P<last>_backup_stop_sentinel\.json|/)")
_CHANGE = re.compile(r"db/wal_005/(?P<name>[0-9A-F]{24})")
_NIGHTLY = re.compile(r"(?:vault|data)/(?P<part>vault|heartbeat|data)-\d{4}-\d{2}-\d{2}\.")
_TIMELINE = 8
_WEEK = timedelta(days=7)
_WEEKS_SEEN = 4
_AT_ONCE = 8


@dataclass
class _Backup:
    name: str
    files: list[Stored] = field(default_factory=list)
    # A full backup's last file, which says it is whole
    ending: list[Stored] = field(default_factory=list)

    @property
    def stored_at(self) -> datetime:
        return max(file.stored_at for file in [*self.files, *self.ending])

    @property
    def segment(self) -> str:
        return self.name[_TIMELINE:]


def old_backups(objects: Iterable[Stored], before: datetime) -> list[_Backup]:
    """The backups that may go so that every moment since `before` can still be restored."""
    parts = _by_part(objects)
    going: list[_Backup] = []
    for part, backups in parts.items():
        if part == "change":
            continue
        old = [backup for backup in backups if backup.stored_at < before]
        whole = [backup for backup in old if backup.ending or part != "full"]
        last = max(whole, key=lambda backup: backup.stored_at, default=None)
        going += [backup for backup in old if backup is not last]
    kept = [full for full in parts["full"] if full.ending and full not in going]
    # The changes each kept full backup is brought forward with; with no full backup, none is known to be of no use
    needed = min((full.segment for full in kept), default="")
    going += [change for change in parts["change"] if change.stored_at < before and change.segment < needed]
    return going


def _by_part(objects: Iterable[Stored]) -> dict[str, list[_Backup]]:
    found: dict[str, dict[str, _Backup]] = {"full": {}, "vault": {}, "heartbeat": {}, "data": {}, "change": {}}
    for stored in objects:
        path = stored.key.removeprefix(BACKUPS_PREFIX)
        if full := _FULL.match(path):
            backup = found["full"].setdefault(full["name"], _Backup(full["name"]))
            (backup.files if full["last"] == "/" else backup.ending).append(stored)
        elif change := _CHANGE.match(path):
            found["change"][path] = _Backup(change["name"], [stored])
        elif nightly := _NIGHTLY.match(path):
            found[nightly["part"]][path] = _Backup(path, [stored])
    return {part: list(backups.values()) for part, backups in found.items()}


def _count(objects: Sequence[Stored], before: datetime, now: datetime) -> OldBackups:
    going = old_backups(objects, before)
    recent = [stored for stored in objects if stored.stored_at >= now - _WEEKS_SEEN * _WEEK]
    first = min((stored.stored_at for stored in objects), default=now)
    weeks = min(max((now - first) / _WEEK, 1), _WEEKS_SEEN)
    return OldBackups(
        count=len(going),
        size_bytes=sum(file.size for backup in going for file in [*backup.files, *backup.ending]),
        weekly_bytes=round(sum(stored.size for stored in recent) / weeks),
    )


class Cleaner:
    """One cleanup at a time. It goes on after the request that asked for it: asked again, it says how it went."""

    def __init__(
        self, vault: Vault, client: httpx2.AsyncClient, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._vault = vault
        self._client = client
        self._clock = clock
        self._running: tuple[Cleanup, asyncio.Task[CopyProblem | None]] | None = None

    async def look(self, asked: Cleanup) -> OldBackups:
        """How many backups the cleanup would delete: nothing is."""
        saved = await self._bucket(asked)
        try:
            objects = await S3(saved.bucket, self._client).objects(BACKUPS_PREFIX)
        except S3Error as error:
            get_logger().error("The bucket's backups could not be listed", error=str(error))
            raise NoAnswerError from None
        return _count(objects, asked.before, self._clock())

    async def delete(self, asked: Cleanup) -> CleanupView:
        """Start the cleanup, unless one is under way, and wait for it a while. One cut short goes on from there."""
        if self._running is None or (self._running[1].done() and self._running[0] != asked):
            saved = await self._bucket(asked)
            self._running = asked, asyncio.create_task(self._delete(saved, asked.before))
        current, task = self._running
        await asyncio.wait({task}, timeout=WAIT_SECONDS)
        if not task.done() or current != asked:
            return CleanupView(running=True, problem=None)
        self._running = None
        return CleanupView(running=False, problem=task.result())

    async def stop(self) -> None:
        if self._running is not None:
            self._running[1].cancel()
            await asyncio.wait({self._running[1]})

    async def _bucket(self, asked: Cleanup) -> SavedBucket:
        """The bucket asked about, its key's use written down; refused for one replaced since, or a recent moment."""
        if asked.before > self._clock() - timedelta(days=LOCK_DAYS):
            raise TooRecentError
        saved = await run_in_threadpool(read_bucket, self._vault, asked.user)
        if saved.secret_id != asked.secret_id:
            raise SecretNotFoundError
        await run_in_threadpool(
            self._vault.record_use, saved.secret_id, connection=CONNECTION, run=None, host=saved.bucket.address
        )
        return saved

    async def _delete(self, saved: SavedBucket, before: datetime) -> CopyProblem | None:
        s3 = S3(saved.bucket, self._client)
        try:
            there = {stored.key: stored for stored in await s3.objects(BACKUPS_PREFIX)}
            going = old_backups(there.values(), before)
            # First what says a full backup is whole: cut short, no part of one passes for all of it
            await self._delete_files(s3, saved, there, [file for backup in going for file in backup.ending])
            await self._delete_files(s3, saved, there, [file for backup in going for file in backup.files])
        except Exception as error:  # noqa: BLE001 - whatever stopped it, it must show
            problem = problem_of(error)
            why = str(error) if isinstance(error, S3Error) else type(error).__name__
            get_logger().error("Deleting the old backups stopped", problem=problem, error=why)
            return problem
        get_logger().info("Deleted old backups in the bucket", backups=len(going))
        return None

    async def _delete_files(self, s3: S3, saved: SavedBucket, there: dict[str, Stored], files: list[Stored]) -> None:
        """`there`: what the bucket holds, without each file once it is deleted."""
        state = state_of(self._vault, saved)
        for start in range(0, len(files), _AT_ONCE):
            batch = files[start : start + _AT_ONCE]
            ended = await asyncio.gather(*(s3.delete(file.key) for file in batch), return_exceptions=True)
            gone = [there.pop(file.key) for file, error in zip(batch, ended, strict=True) if error is None]
            # Going back to a time must not be offered from a full backup that is gone
            since = oldest_full(there.values()) if oldest_full(gone) else None
            await run_in_threadpool(state.freed, sum(file.size for file in gone), since)
            for error in ended:
                if error is not None:
                    raise error


def add_cleanup(app: FastAPI, cleaner: Cleaner) -> None:
    @app.post("/bucket/old")
    async def old(body: Cleanup) -> OldBackups:
        """How many backups a cleanup would delete, and what that frees. It deletes nothing."""
        return await cleaner.look(body)

    @app.post("/bucket/cleanup")
    async def delete(body: Cleanup) -> CleanupView:
        """Delete them. The answer comes at the end, or sooner when it takes long: asked again, it says how it went."""
        return await cleaner.delete(body)
