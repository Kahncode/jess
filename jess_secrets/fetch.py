"""
Backups fetched back from the bucket (tech §2.8): `python -m jess secrets fetch`, a one-shot the host tools start.

- **For a moment older than the ones on this server** (`jess go-back`): the last full backup before it, and the changes
  up to the next one. The bucket is the vault's.
- **For a new server** (`jess restore`): the newest of everything, the vault with the key of the recovery kit beside it.
  The bucket is the kit's.

What to fetch comes as JSON on the standard input (`Asked`), so a kit is never an argument; what was fetched goes to the
standard output (`Fetched`). It only reads the bucket.
"""

import asyncio
import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path, PurePosixPath

import httpx2
from pydantic import AwareDatetime, BaseModel, ConfigDict

from jess_secrets import kit
from jess_secrets.errors import State, VaultError
from jess_secrets.key_file import key_of, write_key
from jess_secrets.s3 import BACKUPS_PREFIX, S3, Listed
from jess_secrets.vault import Vault
from shared.backups import is_full_backup
from shared.secrets_contract import Bucket

VAULT_FILE, KEY_FILE, DATA_FILE, RELEASE_FILE = "vault.db", "master.key", "data.bundle", "release.json"
_AT_ONCE = 8
_SEGMENT_BYTES = 16 * 1024 * 1024
_SENTINEL = re.compile(
    r"db/basebackups_005/(?P<name>base_(?P<timeline>[0-9A-F]{8})(?P<segment>[0-9A-F]{16}))_backup_stop"
)
_WAL = re.compile(r"db/wal_005/(?P<timeline>[0-9A-F]{8})(?P<segment>[0-9A-F]{16})\b")
_HISTORY = re.compile(r"db/wal_005/[0-9A-F]{8}\.history\.")
# Also the later ones of a day, which the copy puts beside the first under their hash
_VAULT = re.compile(r"vault/vault-\d{4}-\d\d-\d\d\.db(\.[0-9a-f]{32})?$")
_DATA = re.compile(r"data/data-\d{4}-\d\d-\d\d\.bundle(\.[0-9a-f]{32})?$")
_RELEASE = re.compile(r"release\.json(\.[0-9a-f]{32})?$")


class NothingToFetchError(VaultError):
    """The bucket doesn't hold what is needed: the message says what."""


class Asked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The moment to go back to; None: the newest of everything
    until: AwareDatetime | None = None
    # The recovery kit's text, on a new server
    kit: str | None = None
    # Only which release made the backups, before anything is changed
    release_only: bool = False


class Fetched(BaseModel):
    # The full backup to start from, as wal-g names it
    backup: str | None = None
    # What backups/release.json says: the version that wrote the backups, and its address
    release: dict[str, str] | None = None


class Fetch:
    def __init__(self, bucket: Bucket, client: httpx2.AsyncClient, to: Path) -> None:
        self._s3 = S3(bucket, client)
        self._to = to

    async def release(self) -> Fetched:
        there = await self._there()
        path = self._to / RELEASE_FILE
        await self._get(_newest(there, _RELEASE, "the release that made them"), path)
        return Fetched(release=json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8")))

    async def database(self, until: datetime | None) -> Fetched:
        """The full backup to start from, and the changes after it, as wal-g lays them out."""
        there = await self._there()
        full = sorted((each for each in there.values() if is_full_backup(_path(each))), key=_written)
        after = len(full) if until is None else sum(each.written_at <= until for each in full)
        # Written some time after it ended, longer when a copy waited: it may still be from before that moment
        while until is not None and after < len(full) and (await self._ended(full[after]))[0] <= until:
            after += 1
        if after == 0:
            msg = "The bucket has no full backup of the database from before then"
            raise NothingToFetchError(msg)
        first = _parsed(_SENTINEL, full[after - 1])
        last = None
        if after < len(full) and _parsed(_SENTINEL, full[after])["timeline"] == first["timeline"]:
            last = (await self._ended(full[after]))[1] // _SEGMENT_BYTES
        wanted = [each for path, each in there.items() if _is_needed(path, first, last)]
        await self._get_all([(each, self._to / _path(each)) for each in wanted])
        return Fetched(backup=first["name"])

    async def everything(self, key: bytes) -> Fetched:
        there = await self._there()
        vault = self._to / VAULT_FILE
        await self._get(_newest(there, _VAULT, "the vault"), vault)
        if await asyncio.to_thread(lambda: Vault.open(vault, key).state) is not State.OPEN:
            msg = "The kit's key doesn't open the vault in the bucket: use the newest recovery kit"
            raise NothingToFetchError(msg)
        await asyncio.to_thread(write_key, self._to / KEY_FILE, key)
        await self._get(_newest(there, _DATA, "your files"), self._to / DATA_FILE)
        return await self.database(None)

    async def _there(self) -> dict[str, Listed]:
        """What the bucket holds, by its path in backups/. A name that would leave the folder is no backup of ours."""
        found = {_path(each): each for each in await self._s3.objects(BACKUPS_PREFIX)}
        return {path: each for path, each in found.items() if not {"", ".", ".."} & set(path.split("/"))}

    async def _ended(self, ending: Listed) -> tuple[datetime, int]:
        """When a full backup ended, and at which byte of the changes."""
        try:
            told = json.loads(await self._s3.get(ending.key))
            return datetime.fromisoformat(told["FinishTime"]), int(told["FinishLSN"])
        except (ValueError, KeyError, TypeError) as error:
            msg = f"A full backup in the bucket can't be read: {_path(ending)}"
            raise NothingToFetchError(msg) from error

    async def _get(self, listed: Listed, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        await self._s3.download(listed.key, path)

    async def _get_all(self, wanted: list[tuple[Listed, Path]]) -> None:
        slots = asyncio.Semaphore(_AT_ONCE)

        async def one(listed: Listed, path: Path) -> None:
            async with slots:
                await self._get(listed, path)

        try:
            async with asyncio.TaskGroup() as group:
                for listed, path in wanted:
                    group.create_task(one(listed, path))
        except ExceptionGroup as errors:
            # The first stopped the others
            raise errors.exceptions[0] from None


def bucket_and_key(text: str) -> tuple[Bucket, bytes]:
    """What the recovery kit holds. Its lines are `jess_secrets.kit`'s."""
    held = kit.read_text(text)
    if held is None:
        msg = "This isn't a whole recovery kit: paste it from its first line to its check code"
        raise NothingToFetchError(msg)
    key, bucket = held
    if bucket is None:
        msg = "This kit holds no bucket, so it was made before you set one up: use the newest recovery kit"
        raise NothingToFetchError(msg)
    return bucket, key_of(key)


async def fetch(asked: Asked, to: Path, client: httpx2.AsyncClient, saved: Callable[[], Bucket]) -> Fetched:
    """`saved`: the vault's bucket, for a server that runs."""
    if asked.kit is None:
        return await Fetch(saved(), client, to).database(asked.until)
    bucket, key = bucket_and_key(asked.kit)
    getting = Fetch(bucket, client, to)
    return await (getting.release() if asked.release_only else getting.everything(key))


def _path(listed: Listed) -> str:
    return listed.key.removeprefix(BACKUPS_PREFIX)


def _written(listed: Listed) -> tuple[datetime, str]:
    return listed.written_at, listed.key


def _newest(there: dict[str, Listed], pattern: re.Pattern[str], what: str) -> Listed:
    found = [each for path, each in there.items() if pattern.match(path)]
    if not found:
        msg = f"The bucket has no copy of {what}"
        raise NothingToFetchError(msg)
    return max(found, key=_written)


def _parsed(pattern: re.Pattern[str], listed: Listed) -> dict[str, str]:
    found = pattern.match(_path(listed))
    if found is None:
        msg = f"Not a full backup of the database: {_path(listed)}"
        raise NothingToFetchError(msg)
    return found.groupdict()


def _number(segment: str) -> int:
    """A segment's place in its timeline: 256 of them for each of the first 8 digits."""
    return int(segment[:8], 16) * 256 + int(segment[8:], 16)


def _is_needed(path: str, first: dict[str, str], last: int | None) -> bool:
    """The full backup's own files, the changes from its start to `last`, and every timeline's history."""
    if _HISTORY.match(path):
        return True
    if (wal := _WAL.match(path)) is not None:
        number = _number(wal["segment"])
        return wal["timeline"] == first["timeline"] and _number(first["segment"]) <= number <= (last or number)
    parts = PurePosixPath(path).parts
    return (
        parts[:2] == ("db", "basebackups_005") and parts[2].removesuffix("_backup_stop_sentinel.json") == first["name"]
    )
