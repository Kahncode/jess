"""`jess update` and `jess status` on the server: one update at a time, as root."""

import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

from jess_host.install import layout
from jess_host.install.actions import apply_all
from jess_host.install.machine import InstallError
from jess_host.update import timer
from jess_host.update.context import Context, updates_folder
from jess_host.update.flow import How, update
from jess_host.update.state import STATUS_FILE, Store
from jess_host.update.status import render
from jess_host.update.system import SystemInstance

LOCK_FILE = "lock"


@contextmanager
def _only_one(folder: Path) -> Iterator[bool]:
    """Whether this run holds the updater's lock: released when the process ends, however it ends."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / LOCK_FILE).open("a") as file:
        try:
            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def store(instance: SystemInstance) -> Store:
    group = layout.ids(instance.machine).gid(layout.GROUP)
    return Store(updates_folder(instance.root), instance.root / STATUS_FILE, group)


def run_update(root: Path, *, retry_rollback: bool, out: TextIO, how: How = How.BY_HAND) -> int:
    if os.geteuid() != 0:
        out.write("jess update: run it as root, with sudo\n")
        return 1
    instance = SystemInstance(root, out)
    with _only_one(updates_folder(root)) as alone:
        if not alone:
            instance.journal("Another update is running: this one does nothing", error=True)
            return 1
        _schedule(instance)
        return update(Context.open(instance, store(instance)), retry_rollback=retry_rollback, how=how)


def _schedule(instance: SystemInstance) -> None:
    """The timer follows JESS_UPDATE_EVERY in config/.env; a wrong value keeps the timer as it was."""
    every = layout.env_values(instance.machine, instance.root).get(timer.SETTING)
    try:
        apply_all(timer.actions(instance.machine, instance.root, every), instance.machine, instance.journal)
    except InstallError as error:
        instance.journal(f"The updater's timer is unchanged: {error}", error=True)


def run_status(root: Path, out: TextIO) -> int:
    if os.geteuid() != 0:
        out.write("jess status: run it as root, with sudo\n")
        return 1
    instance = SystemInstance(root, out)
    text, code = render(instance, store(instance).load())
    out.write(text + "\n")
    return code
