"""
`jess rotate-key`: a new master key for the vault, then the new recovery kit (tech §6.1).

`secrets` keeps the key in memory, so it is stopped while a one-shot container of its own code, `secrets-rotate`,
encrypts every value again and replaces the key file, then started again, whatever happened. A rotation that fails or
is cut short leaves a key file that opens every value. Never beside an update, which shares the updater's lock, nor
after one that was interrupted: its rollback comes first.
"""

import subprocess
from pathlib import Path
from typing import TextIO

from jess_host.install.stack import WAIT_SECONDS, compose
from jess_host.recovery_kit import Run, recovery_kit, run_command
from jess_host.update.command import only_one
from jess_host.update.context import updates_folder
from jess_host.update.state import STATUS_FILE, Phase, Store


def rotate_key(root: Path, out: TextIO, err: TextIO, run: Run = run_command) -> int:
    """Exit code 0 with the key rotated and the new kit printed, 1 otherwise."""
    folder = updates_folder(root)
    with only_one(folder) as alone:
        if not alone:
            err.write("An update is running: run this again once it is over\n")
            return 1
        if Store(folder, root / STATUS_FILE).load().phase is not Phase.IDLE:
            err.write("An update was interrupted: run `sudo jess update` first\n")
            return 1
        if not _rotated(root, err, run):
            return 1
        out.write(
            "The vault has a new key, and every value was encrypted again with it. The old kit opens it no more.\n"
        )
        return recovery_kit(root, out, err, run)


def _rotated(root: Path, err: TextIO, run: Run) -> bool:
    try:
        problem = _problem(run, compose(root, "stop", "secrets")) or _problem(
            run, compose(root, "run", "--rm", "--no-deps", "-T", "secrets-rotate")
        )
    finally:
        # Also after a failure or an interruption: with the key file on disk, old or new, the vault opens
        waited = ("--detach", "--wait", "--wait-timeout", str(WAIT_SECONDS))
        not_started = _problem(run, compose(root, "up", *waited, "secrets"))
    if problem:
        err.write(f"Couldn't rotate the key: {problem}\nEvery saved value still opens. Run this again to try again.\n")
    if not_started:
        err.write(f"`secrets` didn't start again: {not_started}\n")
    return not problem and not not_started


def _problem(run: Run, argv: tuple[str, ...]) -> str:
    """Why the command failed; empty when it worked."""
    try:
        done = run(argv, "")
    except (OSError, subprocess.SubprocessError) as error:
        return type(error).__name__
    return "" if done.returncode == 0 else done.stderr.strip() or f"exit code {done.returncode}"
