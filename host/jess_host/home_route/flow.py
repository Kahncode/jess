"""
The home route's two containers, on or off (tech §5.5).

config/.env says which, so every later start of the stack, an update's included, takes them along or leaves them out.
Compose pulls Tailscale's own image, pinned by digest in the release's Compose file, as it does PostgreSQL's.
"""

from pathlib import Path

from jess_host.install import layout, stack
from jess_host.install.actions import apply_all
from jess_host.install.machine import InstallError, Machine
from jess_host.update.folders import empty
from jess_host.update.ports import UpdateError


def turn_on(machine: Machine, root: Path) -> None:
    was_on = stack.has_home_route(layout.env_values(machine, root))
    _set_profile(machine, root, stack.HOME_ROUTE)
    try:
        _compose(machine, root, "up", "--detach", *stack.HOME_SERVICES)
    except UpdateError as error:
        if not was_on:
            # Left on, what fails here would also fail every update
            try:
                turn_off(machine, root)
            except UpdateError as second:
                msg = f"{error}; then turning it off again failed too: {second}"
                raise UpdateError(msg) from error
        raise


def turn_off(machine: Machine, root: Path) -> None:
    # First: whatever fails after it, no later start brings them back
    _set_profile(machine, root, "")
    _compose(machine, root, "--profile", stack.HOME_ROUTE, "rm", "--stop", "--force", *stack.HOME_SERVICES)
    state = root / layout.HOME_EXIT
    try:
        if state.is_dir():
            empty(state)
    except OSError as error:
        msg = f"What {state} holds can't be deleted: {error.strerror}"
        raise UpdateError(msg) from error


def _set_profile(machine: Machine, root: Path, profile: str) -> None:
    try:
        apply_all(layout.env_file(machine, root, {stack.PROFILES: profile}), machine, lambda _line: None)
    except (InstallError, OSError) as error:
        msg = f"config/.env can't be written: {error}"
        raise UpdateError(msg) from error


def _compose(machine: Machine, root: Path, *arguments: str) -> None:
    done = machine.run(stack.compose(root, *arguments))
    if done.code != 0:
        raise UpdateError((done.stderr.strip().splitlines() or [f"exit code {done.code}"])[-1])
