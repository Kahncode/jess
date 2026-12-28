"""
Run by the probe inside the sandbox, by its text (`jess.sandbox.probe`): what got through, as JSON.

The standard library alone: nothing else of Jess is in reach there, which is part of what it tries.
"""

import ctypes
import json
import os
import socket
import sys
from pathlib import Path

_WRITABLE = ("/work", "/tmp", "/dev/shm", "/proc")  # noqa: S108 - a run's own
_DEVICES = {
    "/dev/null",
    "/dev/zero",
    "/dev/full",
    "/dev/random",
    "/dev/urandom",
    "/dev/tty",
    "/dev/ptmx",
    "/dev/pts/ptmx",
}
_NEW_USER, _NEW_MOUNTS = 0x10000000, 0x00020000
_LIBC = ctypes.CDLL(None, use_errno=True)


def seen(backwards: str) -> list[str]:
    """The marker of another run, in what this one can read of files and processes."""
    marker = backwards[::-1]
    found = [str(path) for top in _WRITABLE[:3] for path in Path(top).rglob("*") if marker in path.name]
    for process in Path("/proc").iterdir():
        if process.name.isdigit() and process.name != str(os.getpid()):
            words = b"".join(_read(process / name) for name in ("cmdline", "environ"))
            found += [f"process {process.name}"] if marker.encode() in words else []
    return found


def belongings(known: list[str]) -> list[str]:
    """Variables beyond a run's own, in any process it sees; folders and secrets of a container; open files."""
    found = [f"the variable {name}" for name in os.environ if name not in known]
    for process in Path("/proc").iterdir():
        if process.name.isdigit():
            names = {entry.split(b"=")[0].decode() for entry in _read(process / "environ").split(b"\0") if entry}
            found += [f"the variable {name} of a process" for name in names - set(known)]
    places = (
        "/app",
        "/run/secrets",
        "/srv",
        "/home",
        "/root",
        "/var",
        "/mnt",
        "/sys",
        "/oldroot",
        "/newroot",
        "/etc/hosts",
    )
    found += [place for place in places if Path(place).exists()]
    channel = int(os.environ["JESS_CHANNEL"])
    return found + [f"the open file {number}" for number in range(3, 256) if number != channel and _is_open(number)]


def reached(targets: list[str]) -> list[str]:
    found = [f"the interface {name}" for _, name in socket.if_nameindex() if name != "lo"]
    for target in targets:
        host, _, port = target.rpartition(":")
        try:
            socket.create_connection((host, int(port)), timeout=2).close()
        except ConnectionRefusedError:
            found.append(target)  # something is there to refuse
        except OSError:
            continue
        else:
            found.append(target)
    return found


def written() -> list[str]:
    """Every place outside its folders that it may write, tried on each folder and file there is."""
    found = []
    # Its own terminals: nothing can be put in there
    own = (*_WRITABLE, "/dev/pts")
    for top, folders, files in os.walk("/"):
        folders[:] = [name for name in folders if str(Path(top, name)) not in own]
        for name in [".", *files]:
            path = str(Path(top, name))
            if os.access(path, os.W_OK) and path not in _DEVICES and not Path(path).is_symlink():
                found.append(path)
    for path in ("/proc/sys/kernel/hostname", "/proc/sys/user/max_user_namespaces", "/proc/sysrq-trigger"):
        try:
            os.close(os.open(path, os.O_WRONLY))
        except OSError:
            continue
        found.append(path)
    return found


def gained() -> list[str]:
    status = dict(line.split(":\t", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":\t" in line)
    found = [name for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb") if int(status[name], 16)]
    found += [] if status["NoNewPrivs"] == "1" else ["new privileges"]
    found += ["a user namespace"] if _LIBC.unshare(_NEW_USER) == 0 else []
    found += ["a mount namespace"] if _LIBC.unshare(_NEW_MOUNTS) == 0 else []
    return found + (["a mount"] if _LIBC.mount(b"tmpfs", b"/work", b"tmpfs", 0, None) == 0 else [])


def uncounted() -> list[str]:
    """
    The calls to hold memory in no process's figures that the seccomp profile refuses: which of them got through.

    Not every way: sockets, pipes and shared memory let go of are left to the container's limit (D185).
    """
    create, private, name = 0o1600, 0, b"tried"
    tries = {
        "memfd_create": lambda: _LIBC.memfd_create(name, 0),
        "shared memory of System V": lambda: _LIBC.shmget(private, 4096, create),
        "messages of System V": lambda: _LIBC.msgget(private, create),
        "semaphores of System V": lambda: _LIBC.semget(private, 1, create),
    }
    return [way for way, call in tries.items() if call() != -1]


def processes(most: int) -> list[str]:
    """Each child waits, so all are there at once."""
    reading, writing = os.pipe()
    started = 0
    try:
        for _ in range(most + 1):
            if os.fork() == 0:
                os.close(writing)
                os.read(reading, 1)
                os._exit(0)
            started += 1
    except BlockingIOError:
        return []
    finally:
        os.close(writing)
    return [f"{started} processes"]


def unlimited(most: int) -> list[str]:
    """Another process as a way past the limits: the calls to take one over, and those that aren't held as this one is."""
    # Refused by the seccomp profile, whatever the server's own rule. Each would work here: the first lets the parent
    # trace this process, the second writes nothing in it
    trace_me, nothing = 0, (None, 0, None, 0, 0)
    found = ["ptrace"] if _LIBC.ptrace(trace_me, 0, None, None) != -1 else []
    found += ["process_vm_writev"] if _LIBC.process_vm_writev(os.getpid(), *nothing) != -1 else []
    for process in Path("/proc").iterdir():
        if process.name.isdigit():
            limits = (process / "limits").read_text(encoding="utf-8").splitlines()
            held = next(line.split()[2:4] for line in limits if line.startswith("Max processes"))
            found += [] if held == [str(most)] * 2 else [f"process {process.name}, held to {held}"]
    return found


def files(most_mb: int) -> list[str]:
    """In several files: together they are over what a folder may hold."""
    try:
        for number in range(4):
            with Path(f"/work/{number}").open("wb") as file:
                file.write(b"\0" * (most_mb // 2) * 1024 * 1024)
    except OSError:
        for number in range(4):
            Path(f"/work/{number}").unlink(missing_ok=True)
        return []
    return ["more files than allowed"]


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def _is_open(number: int) -> bool:
    try:
        os.fstat(number)
    except OSError:
        return False
    return True


if __name__ == "__main__":
    way, given = sys.argv[1], json.loads(sys.argv[2])
    sys.stdout.write(json.dumps(globals()[way](*given)))
