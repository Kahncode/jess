"""
The instance's folders and secrets, as the layout of these host tools wants them (tech §1.14).

At every start, `repair` gives the folders back their owner, group and mode, and loads the sandbox's AppArmor profile
if it isn't. During an update, `apply_layout` creates what the new release's layout adds: only that release's host tools
know it, so `jess layout` runs it from them.
"""

import shutil
from collections.abc import Sequence
from pathlib import Path

from jess_host.install import apparmor, layout
from jess_host.install.actions import Action, apply
from jess_host.install.machine import InstallError, Machine
from jess_host.update.ports import UpdateError


def repair(machine: Machine, root: Path) -> list[str]:
    """Fix each folder that differs, and the sandbox's profile, and say what was fixed. Never what is inside them."""
    return _apply([*layout.folders(machine, root, layout.ids(machine)), *apparmor.actions(machine)], machine)


def apply_layout(machine: Machine, root: Path) -> list[str]:
    """Create what is missing, secrets included, and fix what differs. An existing secret keeps its value."""
    return _apply(layout.changes(machine, root), machine)


def empty(folder: Path) -> None:
    """Delete all that is in it, and follow no link out of it."""
    for path in folder.iterdir():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()


def _apply(actions: Sequence[Action], machine: Machine) -> list[str]:
    done: list[str] = []
    try:
        for action in actions:
            apply(action, machine)
            done.append(action.summary)
    except (InstallError, OSError, KeyError) as error:
        msg = f"{error}; done so far: {', '.join(done) or 'nothing'}"
        raise UpdateError(msg) from error
    return done
