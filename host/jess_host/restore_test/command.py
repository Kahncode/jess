"""`jess restore --test`, as its systemd timer runs it, and what the updater does of it at each of its own runs."""

import os
from pathlib import Path
from typing import TextIO

from jess_host.go_back import command as going_back
from jess_host.restore_test import flow
from jess_host.restore_test.state import Store
from jess_host.restore_test.system import SystemServer
from jess_host.update.context import updates_folder
from jess_host.update.state import Phase
from jess_host.update.system import SystemInstance

# An update under way, its backup and its health check
_WAIT_SECONDS = 3600


def tidy(instance: SystemInstance) -> None:
    flow.tidy(SystemServer(instance), Store(updates_folder(instance.root)))


def run_restore_test(root: Path, out: TextIO) -> int:
    from jess_host.update.command import only_one, store  # noqa: PLC0415 - it runs `tidy` in turn

    if os.geteuid() != 0:
        out.write("jess restore --test: run it as root, with sudo\n")
        return 1
    instance = SystemInstance(root, out)
    # Alone: an update or going back would change the stack, and the database it is compared with, under it
    with only_one(updates_folder(root), wait_seconds=_WAIT_SECONDS) as alone:
        if not alone:
            instance.journal("An update is running: the restore test can't be made now", error=True)
            return flow.NOT_NOW
        if store(instance).load().phase is not Phase.IDLE or not going_back.is_idle(root):
            instance.journal("An update or going back isn't finished: `sudo jess status` says more", error=True)
            return flow.NOT_NOW
        return flow.run_test(SystemServer(instance), Store(updates_folder(root)))
