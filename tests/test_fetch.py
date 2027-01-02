"""Backups fetched back from the bucket (tech §2.8), as `python -m jess secrets fetch` does for the host tools."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx2
import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import SecretNotFoundError
from jess_secrets.fetch import Asked, Fetched, NothingToFetchError, fetch
from jess_secrets.key_file import read_key
from jess_secrets.vault import Vault
from shared.backups import kept_objects
from shared.secrets_contract import Bucket, Kind
from tests.fake_bucket import BUCKET, FakeBucket
from tests.secrets_service import details

DAY = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
SEGMENT = 16 * 1024 * 1024
FIRST, SECOND, OTHER_LINE = (
    "base_000000010000000000000002",
    "base_000000010000000000000006",
    "base_000000020000000000000008",
)


def _full(bucket: FakeBucket, name: str, ended: datetime, last_segment: int, *, copied: timedelta) -> None:
    folder = f"jess/db/basebackups_005/{name}"
    ending = {"FinishTime": ended.isoformat(), "FinishLSN": last_segment * SEGMENT + 80}
    bucket.objects[f"{folder}/tar_partitions/part_1.tar.zst"] = name.encode()
    bucket.objects[f"{folder}_backup_stop_sentinel.json"] = json.dumps(ending).encode()
    bucket.stored_at[f"{folder}_backup_stop_sentinel.json"] = ended + copied


def _sources(bucket: FakeBucket, *contents: bytes) -> list[str]:
    """Files you added, in the bucket under their hash."""
    names = [hashlib.sha256(content).hexdigest() for content in contents]
    bucket.objects |= {f"jess/sources/{name}": content for name, content in zip(names, contents, strict=True)}
    return names


def _object(bucket: FakeBucket, *parts: bytes) -> str:
    """A large file of a project, in the bucket in as many parts."""
    sha256 = hashlib.sha256(b"".join(parts)).hexdigest()
    for number, part in enumerate(parts, 1):
        bucket.objects[f"jess/data/lfs/{sha256}.{number}-{len(parts)}"] = part
    return sha256


@pytest.fixture
def bucket() -> FakeBucket:
    """Two nights on one timeline, the second copied hours late, and one on the timeline going back started."""
    bucket = FakeBucket()
    _full(bucket, FIRST, DAY, 2, copied=timedelta(minutes=5))
    _full(bucket, SECOND, DAY + timedelta(days=1), 6, copied=timedelta(hours=9))
    _full(bucket, OTHER_LINE, DAY + timedelta(days=2), 8, copied=timedelta(minutes=5))
    for number in range(1, 9):
        bucket.objects[f"jess/db/wal_005/0000000100000000{number:08X}.zst"] = b"changes"
    bucket.objects["jess/db/wal_005/000000020000000000000008.zst"] = b"changes"
    bucket.objects["jess/db/wal_005/00000002.history.zst"] = b"history"
    bucket.objects["jess/db/../../escaped"] = b"no"
    return bucket


async def _fetch(bucket: FakeBucket, to: Path, asked: Asked, key: bytes | None = None) -> Fetched:
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(bucket)) as client:
        return await fetch(asked, to, client, lambda: (BUCKET, key))


def _changes(to: Path) -> list[str]:
    return sorted(path.name.removesuffix(".zst") for path in (to / "db" / "wal_005").iterdir())


@pytest.mark.parametrize(
    ("after", "backup", "changes"),
    [
        (timedelta(hours=10), FIRST, [2, 3, 4, 5, 6]),
        # Ended before that moment, though it reached the bucket after it
        (timedelta(days=1, hours=2), SECOND, [6, 7, 8]),
    ],
)
async def test_a_moment_gets_the_full_backup_before_it_and_the_changes_up_to_the_next(
    bucket: FakeBucket, tmp_path: Path, after: timedelta, backup: str, changes: list[int]
) -> None:
    to = tmp_path / "fetched é"

    fetched = await _fetch(bucket, to, Asked(until=DAY + after))

    assert fetched.backup == backup
    segments = [f"0000000100000000{number:08X}" for number in changes]
    # Every timeline's history too: the next one must not take the name of one before
    assert _changes(to) == sorted([*segments, "00000002.history"])
    assert [path.name for path in to.rglob("part_1.tar.zst")] == ["part_1.tar.zst"]
    assert not (tmp_path / "escaped").exists()


async def test_a_moment_gets_the_files_you_added_that_this_server_no_longer_has(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    here, deleted = _sources(bucket, b"a contract", b"an invoice")

    await _fetch(bucket, tmp_path, Asked(until=DAY + timedelta(hours=10), sources_here=frozenset({here})))

    assert [(path.name, path.read_bytes()) for path in (tmp_path / "sources").iterdir()] == [(deleted, b"an invoice")]


async def test_a_moment_before_every_full_backup_fetches_nothing(bucket: FakeBucket, tmp_path: Path) -> None:
    with pytest.raises(NothingToFetchError):
        await _fetch(bucket, tmp_path, Asked(until=DAY - timedelta(minutes=1)))


async def test_full_backups_copied_in_the_same_second_go_by_when_they_ended(tmp_path: Path) -> None:
    """A first copy sends every one there is: here one, the one going back started, and the one after its undoing."""
    bucket = FakeBucket()
    for hours, name in enumerate((FIRST, OTHER_LINE, SECOND)):
        _full(bucket, name, DAY + timedelta(hours=hours), 2 + hours, copied=timedelta(days=1, hours=-hours))
    kit, _ = _lost_server(bucket, tmp_path)
    (tmp_path / "newest").mkdir()

    assert (await _fetch(bucket, tmp_path / "newest", Asked(kit=kit))).backup == SECOND
    then = Asked(until=DAY + timedelta(minutes=30))
    assert (await _fetch(bucket, tmp_path / "then", then)).backup == FIRST


def _lost_server(bucket: FakeBucket, folder: Path) -> tuple[str, bytes]:
    """What a server left in its bucket, with a second snapshot of its vault that night. Its kit and its key."""
    key = new_key()
    vault = Vault.open(folder / "vault.db", key)
    bucket_key = details("backups", Kind.BUCKET_KEY, allowed_hosts=[BUCKET.address])
    vault.store(user=UUID(int=1), details=bucket_key, value=BUCKET.model_dump_json())
    snapshot = folder / "snapshot.db"
    vault.write_snapshot(snapshot)
    night = "jess/vault/vault-2026-12-22.db"
    bucket.objects[night] = b"the first of the night"
    bucket.stored_at[night] = DAY + timedelta(days=2)
    bucket.objects[f"{night}.{'a' * 32}"] = snapshot.read_bytes()
    bucket.stored_at[f"{night}.{'a' * 32}"] = DAY + timedelta(days=3)
    bucket.objects["jess/data/data-2026-12-22.bundle"] = b"files"
    bucket.objects["jess/release.json"] = b'{"version": "0.4.0"}'
    return vault.write_kit(""), key


async def test_a_new_server_gets_the_newest_of_everything_with_its_kit(bucket: FakeBucket, tmp_path: Path) -> None:
    kit, key = _lost_server(bucket, tmp_path)
    [source] = _sources(bucket, b"a contract")
    film = _object(bucket, b"first ", b"second")
    to = tmp_path / "fetched é"
    to.mkdir()

    release = await _fetch(bucket, to, Asked(kit=kit, release_only=True))
    fetched = await _fetch(bucket, to, Asked(kit=kit))

    assert release.release == {"version": "0.4.0"}
    assert fetched.backup == OTHER_LINE
    assert _changes(to) == ["00000002.history", "000000020000000000000008"]
    assert Vault.open(to / "vault.db", read_key(to / "master.key")).bucket() == BUCKET
    assert read_key(to / "master.key") == key
    assert (to / "data.bundle").read_bytes() == b"files"
    assert (to / "sources" / source).read_bytes() == b"a contract"
    parts = kept_objects(to / "data" / "lfs")[film]
    assert b"".join(part.read_bytes() for part in parts) == b"first second"


async def test_a_kit_that_is_old_or_cut_short_is_refused_before_anything_is_used(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    kit, _ = _lost_server(bucket, tmp_path)
    old = kit.replace(_line(kit), f"Vault key: {'A' * 43}=")

    with pytest.raises(NothingToFetchError, match="newest recovery kit"):
        await _fetch(bucket, tmp_path / "old", Asked(kit=old))
    with pytest.raises(NothingToFetchError, match="whole recovery kit"):
        await _fetch(bucket, tmp_path / "cut", Asked(kit="\n".join(kit.splitlines()[:-1])))


async def test_the_test_gets_the_newest_backup_and_leaves_the_vault_where_it_opened_it(
    bucket: FakeBucket, tmp_path: Path
) -> None:
    _, key = _lost_server(bucket, tmp_path)
    [source] = _sources(bucket, b"a contract")
    film = _object(bucket, b"first ", b"second")
    # Sent in part: the bundle that needs it finds it missing
    bucket.objects[f"jess/data/lfs/{'b' * 64}.1-2"] = b"half"
    to = tmp_path / "fetched é"
    to.mkdir()

    fetched = await _fetch(bucket, to, Asked(test=True), key)

    assert (fetched.backup, fetched.sources, fetched.objects) == (OTHER_LINE, [source], [film])
    assert sorted(path.name for path in to.iterdir()) == ["data.bundle", "db"]


@pytest.mark.parametrize("damaged", [b"", b"not a vault", None])
async def test_a_vault_in_the_bucket_that_does_not_open_fails_the_test(
    bucket: FakeBucket, tmp_path: Path, damaged: bytes | None
) -> None:
    _, key = _lost_server(bucket, tmp_path)
    if damaged is None:
        key = new_key()  # a whole one, of another key
    else:
        newest = max((name for name in bucket.objects if "/vault/" in name), key=bucket.stored_at.__getitem__)
        bucket.objects[newest] = damaged

    with pytest.raises(NothingToFetchError, match="doesn't open"):
        await _fetch(bucket, tmp_path / "fetched é", Asked(test=True), key)


@pytest.mark.parametrize("damaged", ["sources", "data/lfs"])
async def test_a_file_that_is_damaged_in_the_bucket_fails_the_test(
    bucket: FakeBucket, tmp_path: Path, damaged: str
) -> None:
    _, key = _lost_server(bucket, tmp_path)
    bucket.objects[f"jess/{damaged}/{hashlib.sha256(b'a contract').hexdigest()}"] = b"a contrac"

    with pytest.raises(NothingToFetchError, match="damaged"):
        await _fetch(bucket, tmp_path, Asked(test=True), key)


async def test_without_a_bucket_there_is_nothing_to_test(tmp_path: Path) -> None:
    def saved() -> tuple[Bucket, bytes | None]:
        raise SecretNotFoundError

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(FakeBucket())) as client:
        assert await fetch(Asked(test=True), tmp_path, client, saved) == Fetched()


def _line(kit: str) -> str:
    return next(line for line in kit.splitlines() if line.startswith("Vault key: "))
