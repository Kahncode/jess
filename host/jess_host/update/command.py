"""`jess update` and `jess status` on the server: one update at a time, as root."""

import fcntl
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

from jess_host.go_back import command as going_back
from jess_host.go_back import unit
from jess_host.home_route import unit as home_route_unit
from jess_host.install import layout, release_note
from jess_host.install.actions import apply_all
from jess_host.install.machine import InstallError
from jess_host.restore_test import command as restore_test
from jess_host.restore_test import unit as restore_test_unit
from jess_host.update import timer
from jess_host.update.context import Context, updates_folder
from jess_host.update.flow import How, update
from jess_host.update.ports import UpdateError
from jess_host.update.state import STATUS_FILE, Kind, Phase, Store, timestamp
from jess_host.update.status import render
from jess_host.update.system import SystemInstance

LOCK_FILE = "lock"
_LOOK_AGAIN_SECONDS = 2


@contextmanager
def only_one(folder: Path, wait_seconds: float = 0) -> Iterator[bool]:
    """Whether this run holds the updater's lock: released when the process ends, however it ends."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    until = time.monotonic() + wait_seconds
    with (folder / LOCK_FILE).open("a") as file:
        while True:
            try:
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    yield False
                    return
                time.sleep(_LOOK_AGAIN_SECONDS)
        yield True


def store(instance: SystemInstance) -> Store:
    group = layout.ids(instance.machine).gid(layout.GROUP)
    return Store(updates_folder(instance.root), instance.root / STATUS_FILE, group)


def run_update(root: Path, *, retry_rollback: bool, out: TextIO, how: How = How.BY_HAND) -> int:
    if os.geteuid() != 0:
        out.write("jess update: run it as root, with sudo\n")
        return 1
    instance = SystemInstance(root, out)
    with only_one(updates_folder(root)) as alone:
        if not alone:
            instance.journal("Another update is running: this one does nothing", error=True)
            return 1
        _schedule(instance)
        restore_test.tidy(instance)
        context = Context.open(instance, store(instance))
        try:
            if context.state.phase is Phase.IDLE and not going_back.recovered(instance, context):
                return 1
        except UpdateError as error:
            context.record(Kind.FAILURE, f"Can't tell whether going back was interrupted: {error}", error=True)
            return 1
        code = update(context, retry_rollback=retry_rollback, how=how)
        _note_release(instance)
        return code


def _note_release(instance: SystemInstance) -> None:
    """Which release writes the backups, for a new server: the one before again after a rollback."""
    try:
        note = release_note.actions(
            instance.machine, instance.root, instance.current().version, timestamp(instance.now())
        )
        apply_all(note, instance.machine, instance.journal)
    except (InstallError, UpdateError, OSError) as error:
        instance.journal(f"The backups don't say which release makes them: {error}", error=True)


def _schedule(instance: SystemInstance) -> None:
    """The timer follows JESS_UPDATE_EVERY in config/.env; a wrong value keeps the timer as it was."""
    every = layout.env_values(instance.machine, instance.root).get(timer.SETTING)
    try:
        apply_all(unit.actions(instance.machine, instance.root), instance.machine, instance.journal)
        apply_all(home_route_unit.actions(instance.machine, instance.root), instance.machine, instance.journal)
        apply_all(restore_test_unit.actions(instance.machine, instance.root), instance.machine, instance.journal)
        apply_all(timer.actions(instance.machine, instance.root, every), instance.machine, instance.journal)
    except InstallError as error:
        instance.journal(f"The timers are unchanged: {error}", error=True)


def run_status(root: Path, out: TextIO) -> int:
    if os.geteuid() != 0:
        out.write("jess status: run it as root, with sudo\n")
        return 1
    instance = SystemInstance(root, out)
    text, code = render(instance, store(instance).load())
    out.write(text + "\n")
    if not going_back.is_idle(root):
        out.write("Going back to an earlier time isn't finished: `sudo jess go-back` finishes it, or returns from it\n")
        return 1
    return code
