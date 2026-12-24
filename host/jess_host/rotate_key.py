"""
A new key for the vault, or a new vault, while `secrets` is stopped: `jess rotate-key` and `jess new-vault`.

`rotate-key` makes a new master key, then the new recovery kit (tech §6.1). `new-vault` starts a vault in the place of
one that can't be opened (tech §2.8, level 4), by the same one-shot container.

`secrets` keeps the key in memory, so it is stopped while a one-shot container of its own code, `secrets-rotate`,
encrypts every value again and replaces the key file, then started again, whatever happened. A rotation that fails or
is cut short leaves a key file that opens every value. Never beside an update, which shares the updater's lock, nor
after one that was interrupted: its rollback comes first.
"""

import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

from jess_host.go_back.command import is_idle
from jess_host.install.stack import WAIT_SECONDS, compose
from jess_host.recovery_kit import Run, recovery_kit, run_command
from jess_host.update.command import only_one
from jess_host.update.context import updates_folder
from jess_host.update.state import STATUS_FILE, Phase, Store


def rotate_key(root: Path, out: TextIO, err: TextIO, run: Run = run_command) -> int:
    """Exit code 0 with the key rotated and the new kit printed, 1 otherwise."""
    with _vault_alone(root, err) as alone:
        if not alone:
            return 1
        problem, started = _with_secrets_stopped(root, err, run)
        if problem:
            err.write(
                f"Couldn't rotate the key: {problem}\nEvery saved value still opens. Run this again to try again.\n"
            )
        if problem or not started:
            return 1
        out.write(
            "The vault has a new key, and every value was encrypted again with it. The old kit opens it no more.\n"
        )
        return recovery_kit(root, out, err, run)


def new_vault(root: Path, out: TextIO, err: TextIO, run: Run = run_command) -> int:
    """Exit code 0 with a new vault in the place of one that can't be opened, 1 otherwise."""
    with _vault_alone(root, err) as alone:
        if not alone:
            return 1
        problem, started = _with_secrets_stopped(root, err, run, "secrets", "new-vault")
        if problem:
            err.write(f"Couldn't start a new vault: {problem}\n")
        if problem or not started:
            return 1
    out.write(
        f"Jess has a new, empty vault. The old one is kept beside it, in {root / 'vault'}.\n"
        "Bring your keys back in Jess, under Settings, Connections, then save the new recovery kit: "
        "sudo jess recovery-kit\n"
    )
    return 0


@contextmanager
def _vault_alone(root: Path, err: TextIO) -> Iterator[bool]:
    """Whether no update runs or waits for its rollback, and none starts meanwhile."""
    folder = updates_folder(root)
    with only_one(folder) as alone:
        interrupted = alone and Store(folder, root / STATUS_FILE).load().phase is not Phase.IDLE
        going_back = alone and not is_idle(root)
        if not alone:
            err.write("An update is running: run this again once it is over\n")
        elif interrupted:
            err.write("An update was interrupted: run `sudo jess update` first\n")
        elif going_back:
            err.write("Going back to an earlier time was interrupted: run `sudo jess go-back` first\n")
        yield alone and not interrupted and not going_back


def _with_secrets_stopped(root: Path, err: TextIO, run: Run, *command: str) -> tuple[str, bool]:
    """Run the one-shot, with its own command or this one: why it failed, if it did, and whether `secrets` is back."""
    try:
        problem = _problem(run, compose(root, "stop", "secrets")) or _problem(
            run, compose(root, "run", "--rm", "--no-deps", "-T", "secrets-rotate", *command)
        )
    finally:
        # Also after a failure or an interruption: with the key file on disk, old or new, the vault opens
        waited = ("--detach", "--wait", "--wait-timeout", str(WAIT_SECONDS))
        not_started = _problem(run, compose(root, "up", *waited, "secrets"))
    if not_started:
        err.write(f"`secrets` didn't start again: {not_started}\n")
    return problem, not not_started


def _problem(run: Run, argv: tuple[str, ...]) -> str:
    """Why the command failed; empty when it worked."""
    try:
        done = run(argv, "")
    except (OSError, subprocess.SubprocessError) as error:
        return type(error).__name__
    return "" if done.returncode == 0 else done.stderr.strip() or f"exit code {done.returncode}"
