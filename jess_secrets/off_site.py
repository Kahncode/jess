"""
The off-site copy (tech §2.8, D63): what changed in `backups/` since the last one, sent to your bucket.

- **The copy never deletes there, and never writes over anything.** A file that changed after it was sent, such as a second
  snapshot in a night, goes beside the first, under its name and its content's hash: a locked bucket keeps both.
- **Nothing changed, nothing sent:** each file's size and time are kept once it is there (`off_site_state`). A file not
  known is looked for in the bucket first, so a lost state sends nothing again.
- **In the order the files were written**, and it stops at the first that fails: a full backup's last file, which says it
  is whole, is never there before the others. A file changed in the last minute may still be written: it waits for the
  next copy, but for the database's changes that Jess says are saved (`saved_to`).
- **Each copy that worked is told** to `copied`, one with nothing to send included: the heartbeat's second sign.
- **One at a time.** A copy goes on after the request that asked for it: the first one may take hours.
"""

import asyncio
import contextlib
import os
import re
import sqlite3
import stat
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from uuid import UUID

import httpx2
from starlette.concurrency import run_in_threadpool

from jess_secrets.bucket import CONNECTION, SavedBucket, read_bucket
from jess_secrets.off_site_state import State
from jess_secrets.s3 import BACKUPS_PREFIX, S3, Content, S3Error, Stored
from jess_secrets.vault import Vault
from shared.backups import finished_at, is_full_backup
from shared.core.logging import get_logger
from shared.secrets_contract import BucketView, CopyProblem

# A file changed more recently may still be written
SETTLED = timedelta(minutes=1)
# How long a request waits for the copy it asked for: `jess` waits longer for the answer
WAIT_SECONDS = 25
# A file of the database's changes, by wal-g: PostgreSQL's name for it, in the order they were made
_CHANGES = re.compile(r"db/wal_005/([0-9A-F]{24})\.[a-z0-9]+")


@dataclass(frozen=True)
class LocalFile:
    path: str
    size: int
    changed: int


class OffSite:
    def __init__(
        self,
        vault: Vault,
        client: httpx2.AsyncClient,
        backups: Path,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        copied: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """`copied`: told that the backups reached the bucket. It never raises."""
        self._vault = vault
        self._client = client
        self._backups = backups
        self._clock = clock
        self._copied = copied
        self._copying: asyncio.Task[None] | None = None

    async def copy(self, user: UUID, saved_to: str | None = None) -> BucketView:
        """
        Start a copy, unless one is under way, and wait for it a while. How the bucket stands then.

        `saved_to`: the files of the database's changes up to this one are whole, however new.
        """
        saved = await run_in_threadpool(read_bucket, self._vault, user)
        if self._copying is None or self._copying.done():
            self._copying = asyncio.create_task(self._copy(saved, saved_to))
        await asyncio.wait({self._copying}, timeout=WAIT_SECONDS)
        return await self.view(user)

    async def view(self, user: UUID) -> BucketView:
        saved = await run_in_threadpool(read_bucket, self._vault, user)
        progress = await run_in_threadpool(state_of(self._vault, saved).read)
        return BucketView(
            secret_id=saved.secret_id,
            address=saved.bucket.address,
            name=saved.bucket.name,
            copied_at=progress.copied_at,
            size_bytes=progress.size or 0,
            copying=self._copying is not None and not self._copying.done(),
            problem=progress.problem,
            since=progress.since,
            problem_detail=progress.detail,
        )

    async def stop(self) -> None:
        if self._copying is not None:
            self._copying.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._copying

    async def _copy(self, saved: SavedBucket, saved_to: str | None) -> None:
        state = state_of(self._vault, saved)
        try:
            await self._send_changes(saved, state, saved_to)
        except Exception as error:  # noqa: BLE001 - whatever stopped it, it must show
            problem = problem_of(error)
            # Never the error's own words but for S3's status and code: they may quote what was sent
            why = str(error) if isinstance(error, S3Error) else type(error).__name__
            get_logger().error("The copy to the bucket stopped", problem=problem, error=why)
            with contextlib.suppress(OSError, sqlite3.Error):
                await run_in_threadpool(state.failed, problem, why)
            return
        if self._copied is not None:
            await self._copied()

    async def _send_changes(self, saved: SavedBucket, state: State, saved_to: str | None) -> None:
        started = self._clock()
        known = await run_in_threadpool(state.start)
        files = await run_in_threadpool(_settled, self._backups, started - SETTLED, saved_to)
        changed = [file for file in files if known.get(file.path) != (file.size, file.changed)]
        if changed:
            await run_in_threadpool(
                self._vault.record_use, saved.secret_id, connection=CONNECTION, run=None, host=saved.bucket.address
            )
            s3 = S3(saved.bucket, self._client)
            if (await run_in_threadpool(state.read)).size is None:
                there = await s3.objects(BACKUPS_PREFIX)
                await run_in_threadpool(state.found, sum(each.size for each in there), oldest_full(there))
            for file in changed:
                await self._send(s3, state, file)
        gone = {path for path in known if not (self._backups / path).exists()}
        await run_in_threadpool(state.forget, gone)
        await run_in_threadpool(state.done, started)
        get_logger().info("Copied the backups to the bucket", files=len(changed))

    async def _send(self, s3: S3, state: State, file: LocalFile) -> None:
        path = self._backups / file.path
        try:
            content = await run_in_threadpool(Content.of, path)
            now = await run_in_threadpool(path.stat)
        except FileNotFoundError:
            return  # an old backup, deleted meanwhile
        if (now.st_size, now.st_mtime_ns) != (file.size, file.changed) or content.size != file.size:
            return  # changed meanwhile: the next copy takes it
        key, etag = f"{BACKUPS_PREFIX}{file.path}", content.md5.hex()
        there = await s3.etag(key)
        if there is not None and there != etag:
            key = f"{key}.{etag}"
            there = await s3.etag(key)
        if there is None:
            await s3.put(key, content)
        await run_in_threadpool(state.add, file.path, file.size, file.changed, sent=there is None)
        if is_full_backup(file.path) and (ended := await run_in_threadpool(finished_at, path)):
            await run_in_threadpool(state.reaches, ended)


def oldest_full(there: Iterable[Stored]) -> datetime | None:
    """When the first full backup there reached the bucket, a little after it ended."""
    stored = [each.stored_at for each in there if is_full_backup(each.key.removeprefix(BACKUPS_PREFIX))]
    return min(stored, default=None)


def state_of(vault: Vault, saved: SavedBucket) -> State:
    return State(vault.path.with_name("off-site.db"), f"{saved.bucket.address}/{saved.bucket.name}")


def _settled(folder: Path, before: datetime, saved_to: str | None) -> list[LocalFile]:
    """The files of the local backups, the oldest first: never one half written, a link or a folder."""

    def stop(error: OSError) -> None:
        raise error

    found: list[LocalFile] = []
    for root, _, names in os.walk(folder, onerror=stop):
        for name in names:
            path = Path(root, name)
            try:
                now = path.lstat()
            except FileNotFoundError:
                continue
            relative = path.relative_to(folder).as_posix()
            whole = now.st_mtime <= before.timestamp() or _is_saved(relative, saved_to)
            if stat.S_ISREG(now.st_mode) and not name.startswith(".") and whole:
                found.append(LocalFile(relative, now.st_size, now.st_mtime_ns))
    return sorted(found, key=lambda file: (file.changed, file.path))


def _is_saved(path: str, saved_to: str | None) -> bool:
    changes = _CHANGES.fullmatch(path)
    return saved_to is not None and changes is not None and changes[1] <= saved_to


def problem_of(error: Exception) -> CopyProblem:
    if not isinstance(error, S3Error):
        return CopyProblem.LOCAL
    if error.status is None or error.status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        return CopyProblem.NO_ANSWER
    return CopyProblem.REFUSED
