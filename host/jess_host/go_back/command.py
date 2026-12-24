"""`jess go-back`, as its systemd unit runs it, and what the updater does of it at each of its own runs."""

import os
from pathlib import Path
from typing import TextIO

from jess_host.go_back.files import SystemBackups
from jess_host.go_back.flow import forget_old, go_back, recover, send
from jess_host.go_back.request import FRESH_SECONDS, discard
from jess_host.go_back.run import GoBack
from jess_host.go_back.state import Stage, Store
from jess_host.install import layout
from jess_host.update.context import Context, updates_folder
from jess_host.update.ports import UpdateError
from jess_host.update.system import SystemInstance


def open_run(instance: SystemInstance, context: Context) -> GoBack:
    ids = layout.ids(instance.machine)
    uid, gid = ids.uid(layout.USER), ids.gid(layout.GROUP)
    if uid is None or gid is None:
        msg = f"The {layout.USER} user or group is missing"
        raise UpdateError(msg)
    store = Store(updates_folder(instance.root))
    return GoBack(context, SystemBackups(instance, instance.admin, (uid, gid)), store, store.load())


def is_idle(root: Path) -> bool:
    return Store(updates_folder(root)).load().stage is Stage.IDLE


def recovered(instance: SystemInstance, context: Context) -> bool:
    """Before an update: finish or return from what was interrupted, and delete what is old. Whether nothing is left."""
    run = open_run(instance, context)
    if recover(run) != 0:
        return False
    forget_old(run)
    send(run)
    return True


def run_go_back(root: Path, out: TextIO) -> int:
    from jess_host.update.command import only_one, store  # noqa: PLC0415 - it runs `recovered` in turn

    if os.geteuid() != 0:
        out.write("jess go-back: run it as root, with sudo\n")
        return 1
    instance = SystemInstance(root, out)
    # An update may be under way: past the time an approval stays fresh, there is nothing to wait for
    with only_one(updates_folder(root), wait_seconds=FRESH_SECONDS) as alone:
        if not alone:
            discard(root)
            instance.journal("An update took too long: confirm it again in Jess's settings", error=True)
            return 1
        try:
            return go_back(open_run(instance, Context.open(instance, store(instance))))
        except UpdateError as error:
            discard(root)
            instance.journal(f"Didn't go back: {error}", error=True)
            return 1
