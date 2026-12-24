"""
`jess setup-code`: a new setup code, from the running app, printed with where to type it (tech §1.9).

The app makes it (`python -m jess setup-code`, run in the `api` container: the host tools never import Jess). It
works once, for 15 minutes, and replaces the last one. It is printed here and nowhere else: not to a log, nor in a
command's arguments.
"""

import re
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from jess_host.doctor.facts import parse_env_file
from jess_host.install.stack import compose

CODE = re.compile(r"^[0-9A-Z]{4}-[0-9A-Z]{4}$")
_TIMEOUT_SECONDS = 60

type Run = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS, check=False)  # noqa: S603


def command(root: Path) -> list[str]:
    return list(compose(root, "exec", "-T", "api", "python", "-m", "jess", "setup-code"))


def setup_code(root: Path, out: TextIO, err: TextIO, run: Run = _run) -> int:
    """Exit code 0 with the code printed, 1 when Jess isn't running or didn't give one."""
    try:
        completed = run(command(root))
    except (OSError, subprocess.TimeoutExpired) as error:
        err.write(f"Couldn't ask Jess for a setup code: {error}\n")
        return 1
    lines = completed.stdout.strip().splitlines()
    code = lines[-1].strip() if lines else ""
    if completed.returncode != 0 or not CODE.match(code):
        reason = completed.stderr.strip() or "is Jess running? `sudo jess status` says"
        err.write(f"Couldn't get a setup code: {reason}\n")
        return 1
    address = _address(root) or "Jess"
    if not _expected(root, run):
        err.write("The vault doesn't answer: the passkey will sign in, but not confirm going back to a time.\n")
    out.write(
        f"Setup code: {code}\n"
        f"It works once, for 15 minutes. Open {address}, choose Use a code, and type it to create a passkey.\n"
    )
    out.flush()
    return 0


def _expected(root: Path, run: Run) -> bool:
    """
    Tell `secrets` that this server asks for a passkey, so the one this code creates may confirm going back to a time.

    From here and not through Jess, which could otherwise add a passkey of its own to those that confirm (D75).
    """
    try:
        return (
            run(compose(root, "exec", "-T", "secrets", "python", "-m", "jess", "secrets", "expect-passkey")).returncode
            == 0
        )
    except OSError, subprocess.TimeoutExpired:
        return False


def _address(root: Path) -> str | None:
    try:
        return parse_env_file((root / "config" / ".env").read_text(encoding="utf-8")).get("JESS_ADDRESS")
    except OSError:
        return None
