"""
Inside a run's namespaces, before the program and after it: its files in, its limits, and the files it leaves out.

It is as confined as the program, which could take it over: nobody believes more of what it says than of the program.
Run by its path, with nothing else of Jess in reach (`jess_sandbox.confine`).
"""

import contextlib
import os
import resource
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import time

_MEGABYTE = 1024 * 1024
_OPEN_FILES = 1024
_NOT_FOUND, _KILLED = 127, 128
# The proxy's certificate authority (jess_sandbox/confine.py): it opens every connection, so no other is trusted
_CA = "/etc/jess/ca/ca.crt"


def main(argv: list[str]) -> int:
    memory_mb, processes, files_mb, channel, left, gate = (int(each) for each in argv[:6])
    program = argv[7:]
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as files:
        files.extractall(filter="data")

    limits = {
        # A process alone. The run's total is counted from outside (jess_sandbox.watch)
        resource.RLIMIT_DATA: memory_mb * _MEGABYTE,
        # This user namespace's own: what other runs start doesn't count
        resource.RLIMIT_NPROC: processes,
        resource.RLIMIT_FSIZE: files_mb * _MEGABYTE,
        resource.RLIMIT_NOFILE: _OPEN_FILES,
        resource.RLIMIT_CORE: 0,
    }
    # The program's, and those of every process it sees: one without them would be a way past them, were it taken over
    everyone = [0, os.getpid(), *([1] if _in_a_run() else [])]

    def limit() -> None:
        for process in everyone:
            for name, most in limits.items():
                resource.prlimit(process, name, (most, most))

    folder = os.getcwd()  # noqa: PTH109
    environment = os.environ | {"JESS_CHANNEL": str(channel)} | (_way_out(gate) if gate else {})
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
        _pack(files, folder)
    return ended.returncode if ended.returncode >= 0 else _KILLED - ended.returncode


def _way_out(gate: int) -> dict[str, str]:
    """Listen on the run's own loopback, and hand that over: whoever calls there is answered from outside the run."""
    with socket.create_server(("127.0.0.1", 0)) as listener, socket.socket(fileno=gate) as outside:
        socket.send_fds(outside, [b"\0"], [listener.fileno()])
        proxy = f"http://127.0.0.1:{listener.getsockname()[1]}"
    names = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
    trusted = ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "PIP_CERT", "GIT_SSL_CAINFO")
    return dict.fromkeys([*names, *map(str.lower, names)], proxy) | dict.fromkeys(trusted, _CA)


def _in_a_run() -> bool:
    """In a process namespace of a run. Anywhere else, the first process and all others are the machine's."""
    with open("/proc/1/comm", encoding="utf-8") as first:  # noqa: PTH123
        return first.read().strip() == "bwrap" and os.getppid() == 1


def _pack(files: tarfile.TarFile, folder: str) -> None:
    """All of the folder, also what the program made unreadable. What can't be packed is left out, and it says so."""
    left_out: list[str] = []
    # By its whole path: closed, it can't be opened from inside
    os.chmod(folder, stat.S_IRWXU)  # noqa: PTH101
    waiting = ["."]
    while waiting:
        path = waiting.pop()
        try:
            mode = os.lstat(path).st_mode
            if stat.S_ISDIR(mode):
                os.chmod(path, stat.S_IMODE(mode) | stat.S_IRWXU)  # noqa: PTH101
                waiting += [os.path.join(path, name) for name in os.listdir(path)]  # noqa: PTH118, PTH208
            elif stat.S_ISREG(mode):
                os.chmod(path, stat.S_IMODE(mode) | stat.S_IRUSR)  # noqa: PTH101
            files.add(path, recursive=False)
        except OSError as error:
            left_out.append(f"{path[:200]}: {error.strerror}")
    if left_out:
        sys.stderr.write(f"files left out: {len(left_out)}, the first {left_out[0]}\n")


def _end_the_others() -> None:
    """What the program left running would go on writing in the files."""
    # Outside a run, -1 below is everything you have running
    if not _in_a_run():
        return
    with contextlib.suppress(ProcessLookupError):
        os.kill(-1, signal.SIGKILL)
    # Its orphans are bubblewrap's to bury
    while len([name for name in os.listdir("/proc") if name.isdigit()]) > 2:  # noqa: PLR2004, PTH208
        time.sleep(0.01)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
