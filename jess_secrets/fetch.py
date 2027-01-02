"""
Backups fetched back from the bucket (tech §2.8): `python -m jess secrets fetch`, a one-shot the host tools start.

- **For a moment older than the ones on this server** (`jess go-back`): the last full backup before it, the changes
  up to the next one, and the files you added that this server no longer has. The bucket is the vault's.
- **For a new server** (`jess restore`): the newest of everything, every file you added and every one of your projects, the vault with the key of the recovery kit beside it,
  and the heartbeat's addresses.
  The bucket is the kit's.
- **For the monthly test** (`jess restore --test`): the newest full backup and the changes after it, from the vault's
  bucket. The newest vault there must open with this server's key; it never leaves this container. Each file you added must be
  what its name, its hash, says, and so must each large file of your projects (`data/lfs/`); none is kept. The newest bundle of the data
  folder is, as it says which of those there must be.

What to fetch comes as JSON on the standard input (`Asked`), so a kit is never an argument; what was fetched goes to the
standard output (`Fetched`). It only reads the bucket.
"""

import asyncio
import hashlib
import json
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path

import httpx2
from pydantic import AwareDatetime, BaseModel, ConfigDict

from jess_secrets import kit
from jess_secrets.calls import at_once
from jess_secrets.changes_needed import is_needed
from jess_secrets.errors import SecretNotFoundError, State, VaultError
from jess_secrets.heartbeat import FILE as HEARTBEAT_FILE
from jess_secrets.key_file import key_of, write_key
from jess_secrets.s3 import BACKUPS_PREFIX, S3, Stored
from jess_secrets.store import has_encrypted_values
from jess_secrets.vault import Vault
from shared.backups import OBJECTS, whole_objects
from shared.secrets_contract import Bucket

VAULT_FILE, KEY_FILE, DATA_FILE, RELEASE_FILE = "vault.db", "master.key", "data.bundle", "release.json"
_SEGMENT_BYTES = 16 * 1024 * 1024
_SENTINEL = re.compile(
    r"db/basebackups_005/(?P<name>base_(?P<timeline>[0-9A-F]{8})(?P<segment>[0-9A-F]{16}))_backup_stop_sentinel\.json$"
)
# Also the later ones of a day, which the copy puts beside the first under their hash
_VAULT = re.compile(r"vault/vault-\d{4}-\d\d-\d\d\.db(\.[0-9a-f]{32})?$")
_HEARTBEAT = re.compile(r"vault/heartbeat-\d{4}-\d\d-\d\d\.json(\.[0-9a-f]{32})?$")
_DATA = re.compile(r"data/data-\d{4}-\d\d-\d\d\.bundle(\.[0-9a-f]{32})?$")
# A file you added, by the hash of its content
_SOURCE = re.compile(r"sources/(?P<sha256>[0-9a-f]{64})$")
# What the bundles only point at, by its hash, or its parts (`shared.backups`)
_OBJECTS = f"data/{OBJECTS}/"
_RELEASE = re.compile(r"release\.json(\.[0-9a-f]{32})?$")


class NothingToFetchError(VaultError):
    """The bucket doesn't hold what is needed: the message says what."""


class Asked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The moment to go back to; None: the newest of everything
    until: AwareDatetime | None = None
    # For that moment: the files you added that this server has, by their hash
    sources_here: frozenset[str] = frozenset()
    # The recovery kit's text, on a new server
    kit: str | None = None
    # Only which release made the backups, before anything is changed
    release_only: bool = False
    # To test that the newest backups restore, on a server that runs
    test: bool = False


class Fetched(BaseModel):
    # The full backup to start from, as wal-g names it. None for a test: no bucket is set up, so there is nothing to test
    backup: str | None = None
    # What backups/release.json says: the version that wrote the backups, and its address
    release: dict[str, str] | None = None
    # For a test: the files you added that the bucket has whole, by their hash
    sources: list[str] = []
    # And the objects of git LFS of the data folder
    objects: list[str] = []


@dataclass(frozen=True)
class _Ended:
    """A full backup that is whole: its name's parts, when it ended, and at which byte of the changes."""

    name: dict[str, str]
    at: datetime
    byte: int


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
        full = await self._full_backups(there)
        after = len(full) if until is None else sum(each.at <= until for each in full)
        if after == 0:
            msg = "The bucket has no full backup of the database from before then"
            raise NothingToFetchError(msg)
        first, following = full[after - 1].name, full[after : after + 1]
        last = None
        if following and following[0].name["timeline"] == first["timeline"]:
            last = following[0].byte // _SEGMENT_BYTES
        wanted = [each for path, each in there.items() if is_needed(path, first, last)]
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
        # Only once one was set up
        if any(map(_HEARTBEAT.match, there)):
            await self._get(_newest(there, _HEARTBEAT, "the heartbeat's addresses"), self._to / HEARTBEAT_FILE)
        await self.bundle()
        await self._get_all(
            [(part, self._to / _path(part)) for parts in (await self._objects()).values() for part in parts]
        )
        await self.sources(frozenset())
        return await self.database(None)

    async def sources(self, here: frozenset[str]) -> None:
        """The files you added, but for those that are here."""
        there = _sources(await self._there())
        await self._get_all([(each, self._to / _path(each)) for sha256, each in there.items() if sha256 not in here])

    async def check_sources(self) -> list[str]:
        """Each file you added must be whole. One at a time, on the disk: they may be larger than the memory."""
        there = _sources(await self._there())
        for sha256, each in there.items():
            with tempfile.TemporaryDirectory(dir=self._to) as folder:
                path = Path(folder) / sha256
                await self._get(each, path)
                if await asyncio.to_thread(_hash_of, path) != sha256:
                    msg = "A file you added is damaged in the bucket"
                    raise NothingToFetchError(msg)
        return sorted(there)

    async def bundle(self) -> None:
        """Before the objects are listed: the copy sends those it points at first."""
        await self._get(_newest(await self._there(), _DATA, "your files"), self._to / DATA_FILE)

    async def check_objects(self) -> list[str]:
        """Each object of git LFS must be whole. As it comes, never on the disk: one may be larger than the room there."""
        there = await self._objects()
        for sha256, parts in there.items():
            digest = hashlib.sha256()
            for part in parts:
                async for chunk in self._s3.chunks(part.key):
                    digest.update(chunk)
            if digest.hexdigest() != sha256:
                msg = "A file of your projects is damaged in the bucket"
                raise NothingToFetchError(msg)
        return sorted(there)

    async def check_vault(self, key: bytes | None) -> None:
        there = await self._there()
        with tempfile.TemporaryDirectory() as folder:
            vault = Path(folder) / VAULT_FILE
            await self._get(_newest(there, _VAULT, "the vault"), vault)
            # An empty file would open as a new vault
            holds = await asyncio.to_thread(has_encrypted_values, vault)
            if not holds or await asyncio.to_thread(lambda: Vault.open(vault, key).state) is not State.OPEN:
                msg = "The vault in the bucket doesn't open with this server's key"
                raise NothingToFetchError(msg)

    async def _there(self) -> dict[str, Stored]:
        """What the bucket holds, by its path in backups/. A name that would leave the folder is no backup of ours."""
        found = {_path(each): each for each in await self._s3.objects(BACKUPS_PREFIX)}
        return {path: each for path, each in found.items() if not {"", ".", ".."} & set(path.split("/"))}

    async def _objects(self) -> dict[str, list[Stored]]:
        """By its hash, each object of git LFS with its parts in order."""
        found = {
            path.removeprefix(_OBJECTS): each
            for path, each in (await self._there()).items()
            if path.startswith(_OBJECTS)
        }
        return {sha256: [found[name] for name in names] for sha256, names in whole_objects(found).items()}

    async def _full_backups(self, there: dict[str, Stored]) -> list[_Ended]:
        """
        The whole ones, the first to end first, as the last file of each says.

        Never by when they reached the bucket: a first copy sends many in the same second, and among them may be one
        that Jess went back to and then left.
        """
        endings = [(name, each) for path, each in there.items() if (name := _SENTINEL.match(path))]
        ended = await at_once([partial(self._ended, name.groupdict(), each) for name, each in endings])
        return sorted((each for each in ended if each is not None), key=lambda each: each.at)

    async def _ended(self, name: dict[str, str], ending: Stored) -> _Ended | None:
        """None: not wal-g's, so not a backup to start from."""
        content = await self._s3.get(ending.key)
        try:
            told = json.loads(content)
            return _Ended(name, datetime.fromisoformat(told["FinishTime"]), int(told["FinishLSN"]))
        except ValueError, KeyError, TypeError:
            return None

    async def _get(self, listed: Stored, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        await self._s3.download(listed.key, path)

    async def _get_all(self, wanted: list[tuple[Stored, Path]]) -> None:
        await at_once([partial(self._get, listed, path) for listed, path in wanted])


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


async def fetch(
    asked: Asked, to: Path, client: httpx2.AsyncClient, saved: Callable[[], tuple[Bucket, bytes | None]]
) -> Fetched:
    """`saved`: the vault's bucket, and its key, for a server that runs."""
    if asked.test:
        try:
            bucket, key = saved()
        except SecretNotFoundError:
            return Fetched()
        testing = Fetch(bucket, client, to)
        await testing.check_vault(key)
        await testing.bundle()
        whole = {"sources": await testing.check_sources(), "objects": await testing.check_objects()}
        return (await testing.database(None)).model_copy(update=whole)
    if asked.kit is None:
        getting = Fetch(saved()[0], client, to)
        fetched = await getting.database(asked.until)
        await getting.sources(asked.sources_here)
        return fetched
    bucket, key = bucket_and_key(asked.kit)
    getting = Fetch(bucket, client, to)
    return await (getting.release() if asked.release_only else getting.everything(key))


def _path(listed: Stored) -> str:
    return listed.key.removeprefix(BACKUPS_PREFIX)


def _sources(there: dict[str, Stored]) -> dict[str, Stored]:
    return {found["sha256"]: each for path, each in there.items() if (found := _SOURCE.match(path))}


def _hash_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _written(listed: Stored) -> tuple[datetime, str]:
    return listed.stored_at, listed.key


def _newest(there: dict[str, Stored], pattern: re.Pattern[str], what: str) -> Stored:
    found = [each for path, each in there.items() if pattern.match(path)]
    if not found:
        msg = f"The bucket has no copy of {what}"
        raise NothingToFetchError(msg)
    return max(found, key=_written)
