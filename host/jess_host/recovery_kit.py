"""
`jess recovery-kit`: the current recovery kit, written to a file only root reads and printed (tech §2.8, D62).

`secrets` makes it (`python -m jess secrets recovery-kit`, run in its container: the host tools never import Jess). It
is given the last kit written, on its standard input: while that one is current, it is the one written again, with the
same check code; otherwise a new version is made. The kit holds the vault's master key, so it goes from the container
to the file and the terminal alone: never to a log, a command's arguments or an error's text.

The file is at the instance's root, outside config/, which snapshots copy.
"""

import os
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from jess_host.install.stack import WAIT_SECONDS, compose

KIT_FILE = "recovery-kit.txt"
FIRST_LINE = "Jess recovery kit"
_FILE_MODE = 0o600
# Longer than starting `secrets` again after a rotation waits for
_TIMEOUT_SECONDS = WAIT_SECONDS + 60
_MAX_CHARACTERS = 64 * 1024

# A command and what its standard input gets
type Run = Callable[[Sequence[str], str], subprocess.CompletedProcess[str]]


def run_command(argv: Sequence[str], given: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        argv, input=given, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS, check=False
    )


def recovery_kit(root: Path, out: TextIO, err: TextIO, run: Run = run_command) -> int:
    """Exit code 0 with the kit written and printed, 1 otherwise, saying why."""
    path = root / KIT_FILE
    try:
        made = run(
            compose(root, "exec", "-T", "secrets", "python", "-m", "jess", "secrets", "recovery-kit"), _last(path)
        )
    except (OSError, subprocess.SubprocessError) as error:
        err.write(f"Couldn't ask for the recovery kit: {type(error).__name__}\n")
        return 1
    if made.returncode != 0 or not made.stdout.startswith(FIRST_LINE):
        reason = made.stderr.strip() or "is Jess running? `sudo jess status` says"
        err.write(f"Couldn't make the recovery kit: {reason}\n")
        return 1
    try:
        _write(path, made.stdout)
    except OSError as error:
        err.write(f"Couldn't write the recovery kit in {path}: {error.strerror}\n")
        return 1
    # The kit comes last, so the terminal's last line is its check code
    out.write(
        f"This is your recovery kit, also in {path}, which only root can read.\n"
        "Save it in your password manager, then type the check code from its last line in Jess, in your Inbox.\n\n"
        f"{made.stdout}"
    )
    out.flush()
    return 0


def _last(path: Path) -> str:
    """The kit written before; none when it can't be read. Never through a symlink: the folder is the jess user's."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return ""
    with os.fdopen(fd, encoding="utf-8", errors="replace") as file:
        try:
            return file.read(_MAX_CHARACTERS)
        except OSError:
            return ""


def _write(path: Path, content: str) -> None:
    """In the last one's place at once, for its owner, root, alone from the start (mkstemp's own mode)."""
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            os.fchmod(file.fileno(), _FILE_MODE)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        Path(name).replace(path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
