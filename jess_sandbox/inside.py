"""
Inside a run's namespaces, before the program and after it: its files in, its limits, and the files it leaves out.

It is as confined as the program, which could take it over: nobody believes more of what it says than of the program.
Run by its path, with nothing else of Jess in reach (`jess_sandbox.confine`).
"""

import contextlib
import os
import resource
import signal
import subprocess
import sys
import tarfile
import time

_MEGABYTE = 1024 * 1024
_OPEN_FILES = 1024
_NOT_FOUND, _KILLED = 127, 128


def main(argv: list[str]) -> int:
    memory_mb, processes, files_mb, channel, left = (int(each) for each in argv[:5])
    program = argv[6:]
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as files:
        files.extractall(filter="data")

    def limit() -> None:
        # A process alone. The run's total is counted from outside (jess_sandbox.watch)
        resource.setrlimit(resource.RLIMIT_DATA, (memory_mb * _MEGABYTE, memory_mb * _MEGABYTE))
        # This user namespace's own: what other runs start doesn't count
        resource.setrlimit(resource.RLIMIT_NPROC, (processes, processes))
        resource.setrlimit(resource.RLIMIT_FSIZE, (files_mb * _MEGABYTE, files_mb * _MEGABYTE))
        resource.setrlimit(resource.RLIMIT_NOFILE, (_OPEN_FILES, _OPEN_FILES))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    environment = os.environ | {"JESS_CHANNEL": str(channel)}
    try:
        ended = subprocess.run(  # noqa: S603 - the program asked for, confined
            program,
            stdin=subprocess.DEVNULL,
            env=environment,
            pass_fds=[channel],
            preexec_fn=limit,
            check=False,
        )
    except OSError as error:
        sys.stderr.write(f"{program[0]}: {error.strerror}\n")
        return _NOT_FOUND
    _end_the_others()
    with os.fdopen(left, "wb") as out, tarfile.open(fileobj=out, mode="w|") as files:
        files.add(".")
    return ended.returncode if ended.returncode >= 0 else _KILLED - ended.returncode


def _end_the_others() -> None:
    """What the program left running would go on writing in the files."""
    with open("/proc/1/comm", encoding="utf-8") as first:  # noqa: PTH123
        # Only in a process namespace of a run: anywhere else, -1 below is everything you have running
        if first.read().strip() != "bwrap" or os.getppid() != 1:
            return
    with contextlib.suppress(ProcessLookupError):
        os.kill(-1, signal.SIGKILL)
    # Its orphans are bubblewrap's to bury
    while len([name for name in os.listdir("/proc") if name.isdigit()]) > 2:  # noqa: PLR2004, PTH208
        time.sleep(0.01)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
