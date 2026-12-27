"""
The real `Server` of `jess restore`: the one-shots of `jess go-back`, and folders. Run as root.

What is being brought back stays in updates/restoring/, which root alone enters, until Jess runs with it: there, a
folder means a restore isn't finished. The kit goes to `secrets-fetch` through its standard input alone.
"""

import json
import os
import shutil
from pathlib import Path
from typing import TextIO

from jess_host.go_back.files import SystemBackups, give_to_postgres, keep_sources
from jess_host.install import layout
from jess_host.install.machine import InstallError
from jess_host.recovery_kit import FIRST_LINE
from jess_host.restore.ports import Found, Release
from jess_host.update.context import updates_folder
from jess_host.update.ports import UpdateError
from jess_host.update.system import SystemInstance

_LAST_LINE = "Check code:"
_MAX_KIT_LINES = 100
_MAX_KIT_CHARACTERS = 64 * 1024


class NewServer:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._work = updates_folder(root) / "restoring"

    def found(self) -> Found:
        in_place = _holds_something(self._root / "db")
        if self._work.exists():
            return Found.IN_PLACE if in_place else Found.HALF_FETCHED
        there = in_place or _holds_something(self._root / "data") or (self._root / "vault" / "vault.db").exists()
        return Found.JESS if there else Found.NOTHING

    def begin(self) -> None:
        if self._work.exists():
            # A restore cut short, which only began with these empty: what they hold is what it brought
            _empty(self._root / "data")
            _empty(self._root / layout.DATABASE_BACKUPS)
            shutil.rmtree(self._work)
        self._work.mkdir(mode=0o700)

    def look(self, kit: str) -> None:
        self._fetch(self._work / "release", {"kit": kit, "release_only": True})

    def release(self) -> Release:
        try:
            told = json.loads((self._work / "release" / "release.json").read_text(encoding="utf-8"))
            return Release(str(told["version"]), str(told["address"]))
        except (OSError, ValueError, KeyError, TypeError) as error:
            msg = "The bucket doesn't say which release made the backups"
            raise UpdateError(msg) from error

    def bring_back(self, kit: str) -> None:
        fetched, backups = self._work / "fetched", self._backups()
        backup = str(self._fetch(fetched, {"kit": kit})["backup"])
        backups.restore_files(fetched / "data.bundle")
        keep_sources(fetched, self._root)
        try:
            # Their owner is the `jess` user, as `secrets` needs: it fetched them
            (fetched / "vault.db").chmod(0o600)
            (fetched / "vault.db").replace(self._root / "vault" / "vault.db")
            if (heartbeat := fetched / "heartbeat.json").exists():  # only once one was set up
                heartbeat.chmod(0o600)
                heartbeat.replace(self._root / "vault" / "heartbeat.json")
            (fetched / "master.key").replace(self._root / layout.VAULT_KEY_FOLDER / "master.key")
            give_to_postgres(fetched / "db", self._jess()[1])
        except OSError as error:
            msg = f"What was brought back can't be put in place: {error}"
            raise UpdateError(msg) from error
        # An empty folder gives its place
        backups.move(fetched / "db", self._root / layout.DATABASE_BACKUPS)
        backups.restore(backup, None, self._work / "db", None)
        backups.move(self._work / "db", self._root / "db")
        backups.remove(fetched)

    def resume(self) -> None:
        self._instance().resume()

    def full_backup(self) -> None:
        self._backups().full_backup()

    def end(self) -> None:
        self._backups().remove(self._work)

    def _fetch(self, to: Path, asked: dict[str, str | bool]) -> dict[str, object]:
        to.mkdir(mode=0o700)
        os.chown(to, *self._jess())
        answer = self._backups().one_shot("secrets-fetch", volumes=[f"{to}:/fetched"], given=json.dumps(asked))
        try:
            return json.loads(answer.strip().splitlines()[-1])
        except (ValueError, IndexError) as error:
            msg = "what was brought back from the bucket can't be read"
            raise UpdateError(msg) from error

    def _instance(self) -> SystemInstance:
        # Made when used: it reads config/.env, which the installer has written by then
        return SystemInstance(self._root)

    def _backups(self) -> SystemBackups:
        instance = self._instance()
        return SystemBackups(instance, instance.admin, self._jess())

    def _jess(self) -> tuple[int, int]:
        ids = layout.ids(self._instance().machine)
        uid, gid = ids.uid(layout.USER), ids.gid(layout.GROUP)
        if uid is None or gid is None:
            msg = f"The {layout.USER} user or group is missing"
            raise UpdateError(msg)
        return uid, gid


def read_kit(path: Path | None, out: TextIO) -> str:
    """
    The recovery kit, from a file or pasted. Whether it holds, `secrets` says.

    It may come with the lines `jess recovery-kit` prints before it, which aren't the kit's.
    """
    try:
        text = _pasted(out) if path is None else _of_file(path)
    except (OSError, UnicodeDecodeError) as error:
        msg = f"The recovery kit can't be read: {type(error).__name__}"
        raise InstallError(msg) from error
    lines = text.splitlines()
    first = next((number for number, line in enumerate(lines) if line.strip() == FIRST_LINE), None)
    if first is None:
        msg = f"This isn't a recovery kit: its first line is `{FIRST_LINE}`"
        raise InstallError(msg)
    return "\n".join(lines[first:])


def _of_file(path: Path) -> str:
    with path.open(encoding="utf-8") as file:
        return file.read(_MAX_KIT_CHARACTERS)


def _pasted(out: TextIO) -> str:
    out.write("Paste your recovery kit, down to its check code, then press Enter:\n")
    out.flush()
    lines: list[str] = []
    while len(lines) < _MAX_KIT_LINES:
        try:
            lines.append(input())
        except EOFError:
            break
        if lines[-1].strip().startswith(_LAST_LINE):
            break
    return "\n".join(lines)


def _holds_something(folder: Path) -> bool:
    return folder.is_dir() and any(folder.iterdir())


def _empty(folder: Path) -> None:
    for path in folder.iterdir():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()
