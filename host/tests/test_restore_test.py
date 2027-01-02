"""`jess restore --test` on a fake server: what it finds, that it leaves nothing, and what Jess is told (tech §2.8)."""

from dataclasses import dataclass, field
from pathlib import Path

import pytest
from jess_host.restore_test.flow import FAILED, NOT_NOW, PASSED, Fetched, Restored, run_test, tidy
from jess_host.restore_test.state import Store
from jess_host.restore_test.system import parse_counts, parse_restored
from jess_host.update.ports import UpdateError
from update_fakes import KilledError

ROWS = {"alembic_version": 1, "items": 120, "runs": 40}


@dataclass
class FakeServer:
    """`left`: the containers and files of a test that are on the server now."""

    in_bucket: str | None = "base_1"
    # The files you added: in the bucket, and those the restored database names
    sources: frozenset[str] = frozenset({"a", "b"})
    named: frozenset[str] = frozenset({"a"})
    # The large files that the data folder's bundle points at: "o" is in the bucket
    bundled: frozenset[str] = frozenset({"o"})
    restored: dict[str, int] = field(default_factory=lambda: dict(ROWS))
    # What the database in use still has as it was: rows went and others changed since
    unchanged: dict[str, int] = field(default_factory=lambda: {**ROWS, "runs": 12, "items": 119})
    fail: dict[str, str] = field(default_factory=dict)
    killed_at: str | None = None
    deaf: bool = False
    full: bool = False
    stopped: str | None = None
    left: set[str] = field(default_factory=set)
    told: list[dict[str, str | None]] = field(default_factory=list)

    def _step(self, name: str, leaves: str | None = None) -> None:
        if leaves:
            self.left.add(leaves)
        if self.killed_at == name:
            raise KilledError(name)
        if name in self.fail:
            raise UpdateError(self.fail[name])

    def why_not_now(self) -> str | None:
        return self.stopped

    def lacks_space(self) -> bool:
        return self.full

    def fetch(self) -> Fetched | None:
        assert not self.left
        self._step("fetch", "fetched")
        return (
            None
            if self.in_bucket is None
            else Fetched(self.in_bucket, self.sources, frozenset({"o", "old"}), self.bundled)
        )

    def restore(self, backup: str) -> Restored:
        self._step("restore", "container")
        return Restored(backup, 700, self.restored, self.named)

    def unchanged_rows(self, restored: Restored) -> dict[str, int]:
        assert restored.next_transaction == 700
        self._step("unchanged_rows")
        return self.unchanged

    def clear(self) -> None:
        if self.killed_at is None:
            self.left.clear()

    def report(self, result: dict[str, str | None]) -> None:
        if self.deaf:
            msg = "the admin API doesn't answer"
            raise UpdateError(msg)
        self.told.append(result)

    def now(self) -> float:
        return 1_800_000_000.0

    def journal(self, message: str, *, error: bool = False) -> None:
        pass


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "updates é")


def test_a_backup_that_restores_passes_and_leaves_nothing(store: Store) -> None:
    server = FakeServer()

    assert run_test(server, store) == PASSED

    assert (server.left, [told["outcome"] for told in server.told]) == (set(), ["passed"])


@pytest.mark.parametrize(
    ("damage", "says"),
    [
        (FakeServer(fail={"fetch": "The vault in the bucket doesn't open"}), "The vault in the bucket"),
        (FakeServer(fail={"restore": "one is missing or damaged"}), "missing or damaged"),
        (FakeServer(restored={**ROWS, "items": 118}), "items (118 of at least 119)"),
        (FakeServer(restored={"alembic_version": 1, "items": 120}), "runs (0 of at least 12)"),
        (FakeServer(restored={}, unchanged={}), "isn't Jess's"),
        (FakeServer(named=frozenset({"a", "c"})), "misses 1 of the files you added"),
        (FakeServer(bundled=frozenset({"o", "p"})), "misses 1 of the files of your projects"),
        (FakeServer(full=True), "disk space"),
    ],
)
def test_a_backup_that_does_not_hold_fails_is_told_why_and_leaves_nothing(
    store: Store, damage: FakeServer, says: str
) -> None:
    assert run_test(damage, store) == FAILED

    [told] = damage.told
    assert (told["outcome"], says in (told["reason"] or ""), damage.left) == ("failed", True, set())


@pytest.mark.parametrize(
    ("server", "code"),
    [
        (FakeServer(in_bucket=None), PASSED),
        (FakeServer(stopped="Jess doesn't answer"), NOT_NOW),
        (FakeServer(fail={"unchanged_rows": "PostgreSQL doesn't answer"}), NOT_NOW),
    ],
)
def test_what_says_nothing_of_the_backups_tells_jess_nothing(store: Store, server: FakeServer, code: int) -> None:
    assert run_test(server, store) == code

    assert (server.told, server.left) == ([], set())


@pytest.mark.parametrize("step", ["fetch", "restore"])
def test_what_a_killed_test_left_goes_at_the_updaters_next_run(store: Store, step: str) -> None:
    server = FakeServer(killed_at=step)
    with pytest.raises(KilledError):
        run_test(server, store)
    assert server.left

    server.killed_at = None
    tidy(server, store)

    assert server.left == set()


def test_a_result_jess_missed_reaches_it_once_at_the_next_run(store: Store) -> None:
    server = FakeServer(deaf=True)
    run_test(server, store)
    assert server.told == []

    server.deaf = False
    for _ in range(2):
        tidy(server, store)

    assert len(server.told) == 1


def test_counts_that_are_not_counts_are_refused() -> None:
    assert parse_counts("next|700\nitems|3\n") == {"next": 700, "items": 3}
    with pytest.raises(UpdateError):
        parse_counts("next|700\nitems|")


def test_the_files_the_restored_database_names_are_told_from_its_counts() -> None:
    told = "next|700\nsources|2\nsource|aa\nsource|bb\n"
    assert parse_restored(told) == ({"next": 700, "sources": 2}, frozenset({"aa", "bb"}))
