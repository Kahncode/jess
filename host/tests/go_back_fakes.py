"""
A fake server for `jess go-back`: its databases are folders with a file, so what is moved where is real.

The updater's fake instance holds the release, the pause and the health; here the database it runs on is the one in
`db/`, as PostgreSQL's container would mount it.
"""

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from jess_host.go_back.flow import go_back
from jess_host.go_back.request import FILE
from jess_host.go_back.run import GoBack
from jess_host.go_back.state import Store
from jess_host.update.context import Context, updates_folder
from jess_host.update.ports import UpdateError
from jess_host.update.state import Store as UpdateStore
from jess_host.update.state import timestamp
from update_fakes import FakeInstance, Image

NOW = 1_800_000_000.0
HOUR, DAY = 3600.0, 86400.0


@dataclass
class FakeBackups:
    """What is backed up is a history of (time, tasks): restoring gives the last tasks at a moment."""

    instance: FakeInstance
    history: list[tuple[float, str]]
    full: dict[str, float]
    in_bucket: dict[str, float] = field(default_factory=dict)
    files: str = "files of now"
    commits: dict[str, str] = field(default_factory=dict)
    vault: str = "the keys of now"
    told: list[dict[str, str | None]] = field(default_factory=list)
    started_from: list[str] = field(default_factory=list)
    deaf: bool = False

    def _database(self) -> Path:
        return self.instance.root / "db" / "data.json"

    def save_changes(self) -> None:
        self.instance.step("save_changes")

    def full_backups(self) -> dict[str, float]:
        return self.full

    def fetch_older(self, at: str, to: Path) -> str:
        self.instance.step("fetch_older")
        before = {name: ended for name, ended in self.in_bucket.items() if timestamp(ended) <= at}
        if not before:
            msg = "The bucket has no full backup of the database from before then"
            raise UpdateError(msg)
        to.mkdir(parents=True, exist_ok=True)
        return max(before, key=before.__getitem__)

    def restore(self, backup: str, at: str | None, into: Path, older: Path | None) -> None:
        self.instance.step("restore")
        assert older is None or older.is_dir()
        self.started_from.append(backup)
        shutil.rmtree(into, ignore_errors=True)
        into.mkdir(parents=True)
        tasks = [tasks for when, tasks in self.history if at is None or timestamp(when) <= (at or "")]
        write(into, tasks[-1], keys="the keys of then")

    def dump_kept(self, path: Path) -> None:
        self.instance.step("dump_kept")
        assert self.instance.database["pause"] == "read_only"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(read(self.instance.root)["keys"], encoding="utf-8")

    def load_kept(self, path: Path) -> None:
        self.instance.step("load_kept")
        assert self.instance.running is None
        write(self.instance.root / "db", read(self.instance.root)["tasks"], keys=path.read_text(encoding="utf-8"))

    def save_files(self) -> str:
        self.instance.step("save_files")
        return self._commit()

    def files_back_to(self, at: str) -> None:
        self.instance.step("files_back_to")
        self.files = f"files of {at}"

    def files_return_to(self, commit: str) -> None:
        self.instance.step("files_return_to")
        self.files = self.commits[commit]

    def move(self, path: Path, to: Path) -> None:
        self.instance.step("move")
        assert self.instance.running is None or path != self.instance.root / "db"
        assert not to.exists()
        to.parent.mkdir(parents=True, exist_ok=True)
        path.rename(to)

    def remove(self, folder: Path) -> None:
        self.instance.step("remove")
        shutil.rmtree(folder, ignore_errors=True)

    def full_backup(self) -> None:
        self.instance.step("full_backup")
        self.full[f"after-{len(self.full)}"] = self.instance.now()

    def report(self, result: dict[str, str | None]) -> None:
        if self.deaf:
            msg = "the admin API doesn't answer"
            raise UpdateError(msg)
        if result["id"] not in [each["id"] for each in self.told]:
            self.told.append(result)

    def _commit(self) -> str:
        commit = f"commit-{self.files}"
        self.commits[commit] = self.files
        return commit


def write(folder: Path, tasks: str, *, keys: str) -> None:
    (folder / "data.json").write_text(json.dumps({"tasks": tasks, "keys": keys}), encoding="utf-8")


def read(root: Path) -> dict[str, str]:
    return json.loads((root / "db" / "data.json").read_text(encoding="utf-8"))


@dataclass
class Server:
    root: Path
    instance: FakeInstance
    backups: FakeBackups

    @classmethod
    def with_a_week(cls, root: Path) -> Server:
        """A task an hour ago, another since, a full backup each of the last nights, and older ones in the bucket."""
        (root / "db").mkdir(parents=True)
        (root / "vault").mkdir()
        write(root / "db", "tasks of now", keys="the keys of now")
        instance = FakeInstance(root, {"0.1.0": Image("0.1.0")}, "0.1.0", clock=NOW)
        history = [(NOW - 30 * DAY, "tasks of a month ago"), (NOW - 2 * HOUR, "tasks of then"), (NOW, "tasks of now")]
        nights = {f"night-{n}": NOW - n * DAY - 5 * HOUR for n in range(7)}
        return cls(root, instance, FakeBackups(instance, history, nights, {"old": NOW - 25 * DAY}))

    def confirm(self, id_: str, *, hours_ago: float | None = None, undoes: str | None = None, age: float = 5) -> None:
        """What `secrets` writes once the passkey's answer holds."""
        at = None if hours_ago is None else timestamp(NOW - hours_ago * HOUR)
        change = {"action": "undo" if undoes else "go_back", "at": at, "undoes": undoes}
        approved_at = timestamp(self.instance.now() - age)
        self.write_approval(json.dumps({"format": 1, "id": id_, "change": change, "approved_at": approved_at}))

    def write_approval(self, text: str) -> None:
        (self.root / FILE).write_text(text, encoding="utf-8")

    def run(self) -> int:
        folder = updates_folder(self.root)
        store = Store(folder)
        context = Context.open(self.instance, UpdateStore(folder, self.root / "status.json"))
        return go_back(GoBack(context, self.backups, store, store.load()))

    def state(self) -> tuple[str, str, str]:
        data = read(self.root)
        return data["tasks"], self.backups.files, data["keys"]
