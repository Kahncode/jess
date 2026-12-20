"""At every start: the instance's folders get back the owner, group and mode the installer gave them (tech §1.14)."""

from pathlib import Path

from jess_host.install import layout
from jess_host.install.actions import apply
from jess_host.install.machine import InstallError, Machine
from jess_host.update.ports import UpdateError


def repair(machine: Machine, root: Path) -> list[str]:
    """Fix each folder that differs, and say what was fixed. Never what is inside them."""
    fixed: list[str] = []
    try:
        for action in layout.folders(machine, root, layout.ids(machine)):
            apply(action, machine)
            fixed.append(action.summary)
    except (InstallError, OSError, KeyError) as error:
        msg = f"{error}; fixed so far: {', '.join(fixed) or 'nothing'}"
        raise UpdateError(msg) from error
    return fixed
