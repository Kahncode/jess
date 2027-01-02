"""
The real `Server` of the restore test: three one-shots of the Compose stack, and a folder. Run as root.

`secrets-fetch` brings the backups back and checks the vault, whose key never leaves it; `postgres-restore-test` restores
the database and counts its rows (deploy/postgres/restore.sh). Between them, the `worker`'s image reads
which large files the data folder's bundle points at. All write to updates/restore-test/ alone.
"""

import json
import os
import shutil
from pathlib import Path

from jess_host.go_back.files import SystemBackups, give_to_postgres
from jess_host.install import layout
from jess_host.restore_test.flow import Fetched, Restored
from jess_host.update.context import updates_folder
from jess_host.update.database import DATABASE, postgres_exec, run_command
from jess_host.update.ports import UpdateError
from jess_host.update.snapshot import MARGIN_BYTES
from jess_host.update.system import PROJECT, SystemInstance

FETCH, RESTORE = "secrets-fetch", "postgres-restore-test"
# Jess's own service, which runs beside: only its one-shots are a test's. None other runs under the updater's lock
_READ_BUNDLE = "worker"
_LABEL = "label=com.docker.compose"
_TIMELINE_DIGITS = 8
_SOURCE = "source|"
# `age` counts the transactions since: a row with an older `xmin` than the backup's end was there, as it is
_UNCHANGED = """
    SELECT relname, (xpath('/row/rows/text()', query_to_xml(format(
        'SELECT count(*) AS rows FROM public.%I WHERE age(xmin) > age(''{next}''::xid)', relname
    ), false, true, '')))[1]
    FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
"""


class SystemServer:
    def __init__(self, instance: SystemInstance) -> None:
        self._instance = instance
        self._work = updates_folder(instance.root) / "restore-test"

    def why_not_now(self) -> str | None:
        return None if self._instance.health().ready else "Jess doesn't answer"

    def lacks_space(self) -> bool:
        # The backups, then the database made from them; the data folder's bundle, then the history read from it
        disk = self._instance.disk()
        bundles = (self._instance.root / layout.DATA_BACKUPS).glob("*.bundle")
        bundle = max((path.stat().st_size for path in bundles), default=0)
        return disk.snapshot_free < 2 * (disk.database_size + bundle) + MARGIN_BYTES

    def fetch(self) -> Fetched | None:
        fetched = self._folder("fetched", self._jess())
        answer = self._backups().one_shot(FETCH, volumes=[f"{fetched}:/fetched"], given=json.dumps({"test": True}))
        try:
            told = json.loads(answer.strip().splitlines()[-1])
            backup, sources = told["backup"], frozenset(told["sources"])
            objects = frozenset(told["objects"])
        except (ValueError, KeyError, IndexError, TypeError) as error:
            msg = "the backups fetched from the bucket can't be read"
            raise UpdateError(msg) from error
        if backup is None:
            return None
        named = self._backups().objects_named(fetched)
        give_to_postgres(fetched)
        return Fetched(backup, sources, objects, named)

    def restore(self, backup: str) -> Restored:
        database = self._folder("db", (layout.POSTGRES_ID, layout.POSTGRES_ID))
        counted = self._backups().one_shot(
            RESTORE,
            environment={"BACKUP": backup},
            volumes=[f"{database}:/var/lib/postgresql", f"{self._work / 'fetched'}:/srv/jess/fetched:ro"],
        )
        rows, sources = parse_restored(counted)
        try:
            return Restored(backup, rows.pop("next"), rows, sources)
        except KeyError as error:
            msg = "the restored database's rows can't be counted"
            raise UpdateError(msg) from error

    def unchanged_rows(self, restored: Restored) -> dict[str, int]:
        timeline = self._query("SELECT pg_walfile_name(pg_current_wal_lsn())")[:_TIMELINE_DIGITS]
        if not restored.backup.startswith(f"base_{timeline}"):
            # Jess went back to a time since: the same transaction numbers mean others now
            return {}
        return parse_counts(self._query(_UNCHANGED.format(next=int(restored.next_transaction))))

    def clear(self) -> None:
        # By their labels: a test that was killed leaves its containers running
        for service in (FETCH, RESTORE, _READ_BUNDLE):
            labels = (f"project={PROJECT}", f"service={service}", "oneoff=True")
            named = [part for label in labels for part in ("--filter", f"{_LABEL}.{label}")]
            if ids := self._docker("ps", "--all", "--quiet", *named).split():
                self._docker("rm", "--force", "--volumes", *ids)
        try:
            if self._work.exists():
                shutil.rmtree(self._work)
        except OSError as error:
            msg = f"{self._work} can't be deleted: {error.strerror}"
            raise UpdateError(msg) from error

    def report(self, result: dict[str, str | None]) -> None:
        self._instance.admin.call("POST", "/restore-tests/results", result)

    def now(self) -> float:
        return self._instance.now()

    def journal(self, message: str, *, error: bool = False) -> None:
        self._instance.journal(message, error=error)

    def _folder(self, name: str, owner: tuple[int, int]) -> Path:
        folder = self._work / name
        try:
            self._work.mkdir(mode=0o700, exist_ok=True)
            folder.mkdir(mode=0o700)
            os.chown(folder, *owner)
        except OSError as error:
            msg = f"{folder} can't be made: {error.strerror}"
            raise UpdateError(msg) from error
        return folder

    def _backups(self) -> SystemBackups:
        return SystemBackups(self._instance, self._instance.admin, self._jess())

    def _jess(self) -> tuple[int, int]:
        ids = layout.ids(self._instance.machine)
        uid, gid = ids.uid(layout.USER), ids.gid(layout.GROUP)
        if uid is None or gid is None:
            msg = f"The {layout.USER} user or group is missing"
            raise UpdateError(msg)
        return uid, gid

    def _docker(self, *arguments: str) -> str:
        return run_command(["docker", *arguments])

    def _query(self, sql: str) -> str:
        arguments = ("psql", "--no-psqlrc", "--tuples-only", "--no-align", "--dbname", DATABASE, "--command", sql)
        return run_command(postgres_exec(self._instance.root, *arguments)).strip()


def parse_restored(told: str) -> tuple[dict[str, int], frozenset[str]]:
    """The restored database's counts, and the files you added that it names, one a line as `source|<hash>`."""
    lines = told.splitlines()
    sources = frozenset(line.removeprefix(_SOURCE) for line in lines if line.startswith(_SOURCE))
    return parse_counts("\n".join(line for line in lines if not line.startswith(_SOURCE))), sources


def parse_counts(listed: str) -> dict[str, int]:
    """`name|count`, one a line, as psql prints them."""
    counts: dict[str, int] = {}
    for line in listed.splitlines():
        name, separator, count = line.rpartition("|")
        if not separator or not count.isdigit():
            msg = "the database's rows can't be counted"
            raise UpdateError(msg)
        counts[name] = int(count)
    return counts
