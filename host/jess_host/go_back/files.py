"""
The real `Backups`: the one-shots of the Compose stack, PostgreSQL in its container, and folders. Run as root.

`postgres-restore` restores the database (deploy/postgres/restore.sh), `secrets-fetch` brings older backups back from
the bucket, whose key never leaves `secrets`, and the data repository's own code moves the files, in the `worker`'s
image. No secret is ever an argument: what is one goes through the standard input.
"""

import json
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from datetime import UTC
from pathlib import Path

from jess_host.go_back import kept
from jess_host.go_back.request import moment
from jess_host.install import layout
from jess_host.install.stack import compose
from jess_host.update.api import Admin
from jess_host.update.database import DATABASE, postgres_exec, run_command
from jess_host.update.ports import Instance, UpdateError

# A database of many gigabytes, or its backups from a slow bucket
_TIMEOUT_SECONDS = 3 * 3600
_SAVED_WITHIN_SECONDS = 180
_FULL_BACKUPS = Path("backups") / "db" / "basebackups_005"
_CHANGES = Path("backups") / "db" / "wal_005"
_SENTINEL = "_backup_stop_sentinel.json"
_OLDER = "/srv/jess/older"
_SOURCE = re.compile(r"[0-9a-f]{64}")


class SystemBackups:
    def __init__(self, instance: Instance, admin: Admin, jess: tuple[int, int]) -> None:
        """`jess`: the UID and GID of the `jess` user, which the one-shots of Jess's image run as."""
        self._instance = instance
        self._root = instance.root
        self._admin = admin
        self._jess = jess

    def save_changes(self) -> None:
        # A transaction of its own, so that recovering up to a moment just passed finds one after it
        self._query("SELECT pg_current_xact_id()")
        name = self._query("SELECT pg_walfile_name(pg_current_wal_lsn())")
        self._query("SELECT pg_switch_wal()")
        started = self._instance.now()
        while not (self._root / _CHANGES / f"{name}.zst").exists():
            if self._instance.now() - started > _SAVED_WITHIN_SECONDS:
                msg = "PostgreSQL's last changes don't reach the backups: see the log of the postgres container"
                raise UpdateError(msg)
            self._instance.sleep(1)

    def full_backups(self) -> dict[str, float]:
        ended: dict[str, float] = {}
        for ending in (self._root / _FULL_BACKUPS).glob(f"*{_SENTINEL}"):
            try:
                finish = json.loads(ending.read_text(encoding="utf-8"))["FinishTime"]
                ended[ending.name.removesuffix(_SENTINEL)] = moment(finish).timestamp()
            except OSError, ValueError, KeyError, TypeError:
                continue  # deleted meanwhile, or not wal-g's: not a backup to start from
        return ended

    def fetch_older(self, at: str, to: Path) -> str:
        self.remove(to)
        _folder(to, self._jess)
        asked = {"until": at, "sources_here": sources_here(self._root)}
        answer = self.one_shot("secrets-fetch", volumes=[f"{to}:/fetched"], given=json.dumps(asked))
        keep_sources(to, self._root)
        give_to_postgres(to)
        try:
            return str(json.loads(answer.strip().splitlines()[-1])["backup"])
        except (ValueError, KeyError, IndexError) as error:
            msg = "the backups fetched from the bucket can't be read"
            raise UpdateError(msg) from error

    def restore(self, backup: str, at: str | None, into: Path, older: Path | None) -> None:
        self.remove(into)
        _folder(into, (layout.POSTGRES_ID, layout.POSTGRES_ID))
        # As PostgreSQL reads it: it takes no `T` nor `Z`
        until = moment(at).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S.%f+00") if at else ""
        self.one_shot(
            "postgres-restore",
            environment={"BACKUP": backup, "UNTIL": until, "OLDER": f"{_OLDER}/db" if older else ""},
            volumes=[f"{into}:/var/lib/postgresql", *([f"{older}:{_OLDER}:ro"] if older else [])],
            dependencies=True,
        )

    def dump_kept(self, path: Path) -> None:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        rows = path.with_name(f"{path.name}.rows")
        rows.unlink(missing_ok=True)
        rows.touch(mode=0o600)
        run_command(postgres_exec(self._root, *kept.dump_arguments(), "--dbname", DATABASE), stdout=rows)
        path.touch(mode=0o600)
        with path.open("w", encoding="utf-8") as whole, rows.open(encoding="utf-8") as dumped:
            whole.write(kept.BEFORE)
            shutil.copyfileobj(dumped, whole)
            whole.write(kept.AFTER)
        rows.unlink()

    def load_kept(self, path: Path) -> None:
        self.one_shot("migrate")
        run_command(postgres_exec(self._root, "psql", "--no-psqlrc", "--quiet", "--dbname", DATABASE), stdin=path)

    def save_files(self) -> str:
        return self._data("save").strip()

    def files_back_to(self, at: str) -> None:
        self._data("go-back", at)

    def files_return_to(self, commit: str) -> None:
        self._data("return-to", commit)

    def restore_files(self, bundle: Path, objects: Path | None) -> None:
        """`objects`: the folder of the large files the bundle only points at; None: there are none."""
        volumes, given = [f"{bundle}:/fetched/data.bundle:ro"], ["/fetched/data.bundle"]
        if objects is not None:
            volumes.append(f"{objects}:/fetched/lfs:ro")
            given.append("/fetched/lfs")
        self.one_shot("worker", "data", "restore", *given, volumes=volumes)

    def objects_named(self, folder: Path) -> frozenset[str]:
        """The large files that the bundle fetched there points at, by their hash. The `jess` user owns the folder."""
        listed = self.one_shot("worker", "data", "objects", "/fetched/data.bundle", volumes=[f"{folder}:/fetched"])
        return frozenset(listed.split())

    def move(self, path: Path, to: Path) -> None:
        try:
            to.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.rename(to)
        except OSError as error:
            msg = f"{path} can't be moved to {to}: {error.strerror}"
            raise UpdateError(msg) from error

    def remove(self, folder: Path) -> None:
        try:
            if folder.exists():
                shutil.rmtree(folder)
        except OSError as error:
            msg = f"{folder} can't be deleted: {error.strerror}"
            raise UpdateError(msg) from error

    def full_backup(self) -> None:
        self._run(compose(self._root, "exec", "--no-TTY", "backups", "python", "-m", "jess", "backups", "now"))

    def report(self, result: dict[str, str | None]) -> None:
        self._admin.call("POST", "/going-back/results", result)

    def _data(self, *command: str) -> str:
        return self.one_shot("worker", "data", *command)

    def _query(self, sql: str) -> str:
        arguments = ("psql", "--no-psqlrc", "--tuples-only", "--no-align", "--dbname", DATABASE, "--command", sql)
        return run_command(postgres_exec(self._root, *arguments)).strip()

    def one_shot(
        self,
        service: str,
        *command: str,
        volumes: Sequence[str] = (),
        environment: dict[str, str] | None = None,
        given: str = "",
        dependencies: bool = False,
    ) -> str:
        options = [*([] if dependencies else ["--no-deps"])]
        for name, value in (environment or {}).items():
            options += ["--env", f"{name}={value}"]
        for volume in volumes:
            options += ["--volume", volume]
        return self._run(compose(self._root, "run", "--rm", "--no-TTY", *options, service, *command), given)

    def _run(self, argv: Sequence[str], given: str = "") -> str:
        name = " ".join(argv[argv.index("run" if "run" in argv else "exec") :][:1])
        try:
            done = subprocess.run(  # noqa: S603 - arguments built here, no shell
                list(argv), input=given, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            msg = f"`docker compose {name}` didn't run: {type(error).__name__}"
            raise UpdateError(msg) from error
        if done.returncode != 0:
            lines = done.stderr.strip().splitlines() or [f"exit code {done.returncode}"]
            raise UpdateError(lines[-1])
        return done.stdout


def _folder(path: Path, owner: tuple[int, int]) -> None:
    path.mkdir(mode=0o700, parents=True)
    os.chown(path, *owner)


def sources_here(root: Path) -> list[str]:
    """The files you added whose copy is on this server, by their hash."""
    try:
        return sorted(path.name for path in (root / layout.SOURCE_BACKUPS).iterdir() if _SOURCE.fullmatch(path.name))
    except OSError as error:
        msg = f"The copies of your files can't be listed: {error.strerror}"
        raise UpdateError(msg) from error


def keep_sources(fetched: Path, root: Path) -> None:
    """
    Files you added, fetched by the `jess` user, among the local copies: Jess's worker puts back those it misses.

    Named by their content, so one that is there already is the same.
    """
    folder = fetched / "sources"
    if not folder.exists():
        return
    try:
        for path in folder.iterdir():
            path.chmod(0o640)
            path.replace(root / layout.SOURCE_BACKUPS / path.name)
        folder.rmdir()
    except OSError as error:
        msg = f"The files you added can't be put in place: {error.strerror}"
        raise UpdateError(msg) from error


def keep_objects(fetched: Path, root: Path, jess: tuple[int, int]) -> Path | None:
    """
    The large files of the data folder, fetched by the `jess` user, among the local copies. None: there are none.

    Named by their content, as the files you added.
    """
    folder, to = fetched / "data" / "lfs", root / layout.OBJECT_BACKUPS
    if not folder.exists():
        return None
    try:
        to.mkdir(exist_ok=True)
        os.chown(to, *jess)
        to.chmod(0o2770)
        for path in folder.iterdir():
            path.chmod(0o640)
            path.replace(to / path.name)
    except OSError as error:
        msg = f"The files of your projects can't be put in place: {error.strerror}"
        raise UpdateError(msg) from error
    return to


def give_to_postgres(folder: Path, group: int = layout.POSTGRES_ID) -> None:
    """Backups fetched by the `jess` user, for PostgreSQL's to read; the group too, for those that stay in backups/."""
    for root, _, names in os.walk(folder):
        os.chown(root, layout.POSTGRES_ID, group)
        Path(root).chmod(0o2750)
        for name in names:
            os.chown(Path(root, name), layout.POSTGRES_ID, group, follow_symlinks=False)
            Path(root, name).chmod(0o640)
