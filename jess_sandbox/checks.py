"""
The settings the container must have, looked at from inside: with a weaker one it doesn't start (tech §1.6, D169).

Each is what the kernel says it is, not what deploy/compose.yaml asked for: a Compose file changed by hand, or an
AppArmor profile that isn't loaded, shows here. `jess doctor --security` asks the same of the running container.
"""

import contextlib
import ctypes
import errno
import os
import platform
import subprocess
from collections.abc import Callable
from pathlib import Path

from jess_sandbox import confine
from jess_sandbox.asked import Limits

PROFILE = "jess-sandbox"
TOKEN = Path("/run/secrets/sandbox_token")
# A call Docker's seccomp profile refuses to every container, and so does ours. An operation it doesn't have: without
# a filter the kernel answers something else than EPERM
_KEYCTL = {"x86_64": 250, "aarch64": 219}
_NO_OPERATION = 9999
# What Docker mounts in any container, and the certificate authority of the proxy, which is no secret
_DOCKER_S = {"/etc/hosts", "/etc/hostname", "/etc/resolv.conf", str(TOKEN), f"/etc/{confine.CA}"}
# File systems of the kernel's own, and memory. The root is looked at by itself
_KERNEL_S = {"proc", "sysfs", "tmpfs", "devpts", "mqueue", "cgroup", "cgroup2"}
# As deploy/compose.yaml. Without it, systemd's own limit for the container is one too, far higher
MOST_PROCESSES = 1024
_TRY_SECONDS = 30
_SET_CHILD_SUBREAPER = 36


def problems(root: Path = Path("/")) -> dict[str, str | None]:
    """By setting: what is wrong with it, or None."""
    # The service itself, the container's first process: `check` runs in another, which Docker starts with the settings
    # of now, an AppArmor profile loaded since included
    status = _status(root)
    checks: dict[str, Callable[[], str | None]] = {
        "user": lambda: "it runs as root" if "0" in status["Uid"].split() or "0" in status["Gid"].split() else None,
        "capabilities": lambda: _capabilities(status),
        "no-new-privileges": lambda: None if status["NoNewPrivs"] == "1" else "a program may gain privileges",
        "read-only root": lambda: None if os.statvfs(root).f_flag & os.ST_RDONLY else "the root can be written",
        "seccomp": lambda: _seccomp(status),
        "apparmor": lambda: _apparmor(root),
        "limits": lambda: _limits(root),
        "tmpfs": lambda: _tmpfs(root),
        "mounts": lambda: _mounts(root),
        "namespaces": _namespaces,
    }
    return {name: _said(check) for name, check in checks.items()}


def _said(check: Callable[[], str | None]) -> str | None:
    """What can't be read isn't right."""
    try:
        return check()
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as error:
        return f"it can't be checked: {error}"


def _status(root: Path) -> dict[str, str]:
    lines = (root / "proc/1/status").read_text(encoding="utf-8").splitlines()
    return {name: value.strip() for name, _, value in (line.partition(":") for line in lines)}


def _capabilities(status: dict[str, str]) -> str | None:
    held = [name for name in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb") if int(status[name], 16)]
    return f"it has capabilities ({', '.join(held)})" if held else None


def _seccomp(status: dict[str, str]) -> str | None:
    if status["Seccomp"] != "2":
        return "no seccomp profile is in force"
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall(ctypes.c_long(_KEYCTL[platform.machine()]), ctypes.c_long(_NO_OPERATION), 0, 0, 0, 0)
    if ctypes.get_errno() != errno.EPERM:
        return "its seccomp profile lets through what Docker's refuses"
    try:
        os.close(os.memfd_create("tried"))
    except PermissionError:
        return None
    return "its seccomp profile lets through memfd_create, which ours refuses"


def _apparmor(root: Path) -> str | None:
    enabled = root / "sys/module/apparmor/parameters/enabled"
    # A server without AppArmor, as Docker Desktop's: the other settings hold it
    if not enabled.exists() or enabled.read_text(encoding="utf-8").strip() != "Y":
        return None
    label = (root / "proc/1/attr/apparmor/current").read_text(encoding="utf-8").strip("\0\n ")
    return (
        None
        if label == f"{PROFILE} (enforce)"
        else f"it runs under {label!r}, not {PROFILE!r}: run `jess layout`, then make the container again"
    )


def _limits(root: Path) -> str | None:
    files = {"processes": "pids.max", "memory": "memory.max", "processor": "cpu.max"}
    cgroup = root / "sys/fs/cgroup"
    limits = {name: (cgroup / file).read_text(encoding="utf-8").split()[0] for name, file in files.items()}
    if without := [name for name, limit in limits.items() if limit == "max"]:
        return f"no limit on: {', '.join(without)}"
    if int(limits["processes"]) > MOST_PROCESSES:
        return f"{limits['processes']} processes, more than {MOST_PROCESSES}"
    return None


def _tmpfs(root: Path) -> str | None:
    """Without a size, Docker's `tmpfs` takes up to half of the server's memory."""
    unbounded = [
        point for point, kind, options, _ in _mounted(root) if kind == "tmpfs" and point == "/tmp" and "size=" not in options  # noqa: S108
    ]  # fmt: skip
    return "/tmp has no size" if unbounded else None  # noqa: S108


def _mounts(root: Path) -> str | None:
    others = [
        point for point, kind, _, _ in _mounted(root) if point != "/" and kind not in _KERNEL_S and point not in _DOCKER_S
    ]  # fmt: skip
    # A Docker volume in memory is a tmpfs mounted from elsewhere than its root
    others += [point for point, kind, _, inside in _mounted(root) if kind == "tmpfs" and _is_part(inside, point)]
    return f"it mounts {', '.join(sorted(set(others)))}" if others else None


def _is_part(inside: str, point: str) -> bool:
    return inside != "/" and point not in _DOCKER_S and not point.startswith(("/proc", "/sys", "/dev"))


def _mounted(root: Path) -> list[tuple[str, str, str, str]]:
    """Of each mount: where, its file system, the file system's own options, and which part of it."""
    found: list[tuple[str, str, str, str]] = []
    for line in (root / "proc/self/mountinfo").read_text(encoding="utf-8").splitlines():
        mount, _, system = line.partition(" - ")
        kind, _, options = system.split(" ", 2)
        fields = mount.split(" ")
        found.append((fields[4], kind, options, fields[3]))
    return found


def _namespaces() -> str | None:
    """A run, as every other: bubblewrap says what the server refuses it."""
    # What bubblewrap leaves unburied comes to this process, and not to the service when it isn't the same
    ctypes.CDLL(None).prctl(_SET_CHILD_SUBREAPER, 1, 0, 0, 0)
    # Its status, messages and files, which nobody reads: files of their own, as bubblewrap closes some
    nowhere = [os.open(os.devnull, os.O_RDWR) for _ in range(3)]
    try:
        told, channel, left = nowhere
        tried = subprocess.run(  # noqa: S603 - our own command
            confine.command(("true",), Limits(), told=told, channel=channel, left=left),
            env=confine.environment({}),
            pass_fds=nowhere,
            # No file: an empty tar
            input=b"\0" * 1024,
            capture_output=True,
            timeout=_TRY_SECONDS,
            check=False,
        )
    finally:
        for number in nowhere:
            os.close(number)
        _bury()
    if tried.returncode == 0:
        return None
    last = (tried.stderr.decode(errors="replace").strip().splitlines() or [f"exit code {tried.returncode}"])[-1]
    return f"a run can't be set apart: {last}"


def _bury() -> None:
    """The children there are, all ended: nothing else is started here yet."""
    with contextlib.suppress(ChildProcessError):
        while os.waitpid(-1, 0):
            pass
