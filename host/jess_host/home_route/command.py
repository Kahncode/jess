"""`jess home-route`, as its systemd unit runs it."""

import os
from pathlib import Path
from typing import TextIO

from jess_host.go_back.command import is_idle
from jess_host.home_route.flow import turn_off, turn_on
from jess_host.home_route.request import discard, take, tell_failed
from jess_host.update.command import only_one, store
from jess_host.update.context import updates_folder
from jess_host.update.ports import UpdateError
from jess_host.update.state import Phase
from jess_host.update.system import SystemInstance

# Longer than an update under way when you asked may still take to finish
WAIT_SECONDS = 15 * 60


def run_home_route(root: Path, out: TextIO) -> int:
    if os.geteuid() != 0:
        out.write("jess home-route: run it as root, with sudo\n")
        return 1
    instance = SystemInstance(root, out)
    with only_one(updates_folder(root), wait_seconds=WAIT_SECONDS) as alone:
        try:
            if not alone:
                discard(root)
                return _failed(instance, "An update took too long: ask again in Jess's settings")
            # Read once alone: the last thing you asked for counts
            on = take(root)
            if on is None:
                return 0
            _turn(instance, on=on)
        except UpdateError as error:
            return _failed(instance, f"Browsing from home didn't turn on or off: {error}")
    instance.journal(f"Browsing from home is {'on' if on else 'off'}")
    return 0


def _failed(instance: SystemInstance, why: str) -> int:
    instance.journal(why, error=True)
    try:
        tell_failed(instance.root)
    except UpdateError as error:
        instance.journal(f"Jess can't be told: {error}", error=True)
    return 1


def _turn(instance: SystemInstance, *, on: bool) -> None:
    if not on:
        turn_off(instance.machine, instance.root)
        return
    if store(instance).load().phase is not Phase.IDLE or not is_idle(instance.root):
        msg = "an update or going back to a time needs finishing first: `sudo jess status` says how"
        raise UpdateError(msg)
    turn_on(instance.machine, instance.root)
