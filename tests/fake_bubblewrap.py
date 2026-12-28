"""
bubblewrap's part, without its namespaces, which a development machine or a CI container may refuse.

Run by its path: it says its first process's number as bubblewrap does, starts what the sandbox starts inside, in the
folder given, and ends as it does. What only the namespaces hold is tried on the real container
(`python -m jess sandbox-probe`, `tests.sandbox.weakened`).
"""

import json
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path


def command_in(work: Path, authority: Path | None = None) -> Callable[..., list[str]]:
    # Not at the top: run by its path, it has the standard library alone
    from jess_sandbox import inside  # noqa: PLC0415
    from jess_sandbox.asked import Limits  # noqa: PLC0415

    started_by = Path(inside.__file__)
    if authority is not None:
        # The certificate a run trusts, where this machine has it
        code = started_by.read_text(encoding="utf-8")
        started_by = work / "inside.py"
        started_by.write_text(code.replace('"/etc/jess/ca/ca.crt"', repr(str(authority))), encoding="utf-8")

    def command(  # noqa: PLR0913 - as the one it stands for
        program: tuple[str, ...], limits: Limits, *, told: int, channel: int, left: int, gate: int = 0
    ) -> list[str]:
        ours = (limits.memory_mb, limits.processes, limits.files_mb, channel, left, gate)
        started = [sys.executable, "-I", "-S", str(started_by), *map(str, ours), "--", *program]
        return [sys.executable, "-I", "-S", __file__, str(told), str(work), *started]

    return command


def _main(told: int, work: str, started: list[str]) -> int:
    child = os.fork()
    if child == 0:
        os.close(told)
        # Empty for each run, as its own memory is
        os.chdir(tempfile.mkdtemp(dir=work))
        os.execv(started[0], started)  # noqa: S606 - what the sandbox starts
    os.write(told, json.dumps({"child-pid": child}).encode() + b"\n")
    os.close(told)
    for number in range(3, 64):
        try:
            os.close(number)
        except OSError:
            continue
    _, status = os.waitpid(child, 0)
    return os.waitstatus_to_exitcode(status) & 0xFF


if __name__ == "__main__":
    sys.exit(_main(int(sys.argv[1]), sys.argv[2], sys.argv[3:]))
