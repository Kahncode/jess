"""
bubblewrap's command for a run (tech §1.6): namespaces of its own, a read-only base, and folders in memory that go with it.

What a run sees is what is listed here: programs and libraries of the image, a `/proc` of its own processes, a few
devices, and `/work`, `/tmp` and `/dev/shm`, empty. Nothing of the container's `/app`, `/run`, `/etc` or environment.
"""

import sys
from collections.abc import Mapping
from pathlib import Path

from jess_sandbox.asked import Limits

BWRAP = "/usr/bin/bwrap"
WORK = "/work"
# The proxy's certificate authority, public, where Compose mounts it. In /etc, which the AppArmor profile lets a run have
CA = "jess/ca"
# Files of the image that programs look for in /etc. `passwd` and `group` are a run's own (`etc/`)
_ETC = ("alternatives", "ld.so.cache", "ld.so.conf", "ld.so.conf.d", "ssl/certs", "ssl/openssl.cnf", "mime.types", CA)
_OWN_ETC = Path(__file__).parent / "etc"
# The one file of this program that a run sees: the image puts it beside Python's libraries
INSIDE = Path("/usr/local/lib/jess-sandbox/inside.py")
_USER = "1000"
ENVIRONMENT = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "HOME": WORK,
    "TMPDIR": "/tmp",  # noqa: S108 - the run's own
    "LANG": "C.UTF-8",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONUNBUFFERED": "1",
    # Files go in and out without links or modes (jess/sandbox/files.py): git is told not to look for them
    "GIT_CONFIG_COUNT": "2",
    "GIT_CONFIG_KEY_0": "core.fileMode",
    "GIT_CONFIG_VALUE_0": "false",
    "GIT_CONFIG_KEY_1": "core.symlinks",
    "GIT_CONFIG_VALUE_1": "false",
    "GIT_AUTHOR_NAME": "Jess",
    "GIT_AUTHOR_EMAIL": "jess@localhost",
    "GIT_COMMITTER_NAME": "Jess",
    "GIT_COMMITTER_EMAIL": "jess@localhost",
    # It has nobody to ask
    "GIT_TERMINAL_PROMPT": "0",
}


def environment(given: Mapping[str, str]) -> dict[str, str]:
    """All of a run's variables. bubblewrap itself is started with these alone: a run can read what it was started with."""
    return ENVIRONMENT | dict(given)


def command(  # noqa: PLR0913 - its open files
    program: tuple[str, ...], limits: Limits, *, told: int, channel: int, left: int, gate: int = 0
) -> list[str]:
    """
    `told`, `channel` and `left`: open files, for bubblewrap's status, the run's messages and its files at the end.

    `gate`: another, where a run with a way out hands over what it listens on (`way_out`). 0: it has none.
    """
    megabytes = str(limits.files_mb * 1024 * 1024)
    return [
        # The first to go when the container's memory is full, never the service
        "/usr/bin/choom", "--adjust", "1000", "--",
        BWRAP,
        "--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup",
        # And none may be made in there
        "--disable-userns",
        "--uid", _USER, "--gid", _USER, "--hostname", "run", "--cap-drop", "ALL",
        "--new-session", "--die-with-parent",
        "--ro-bind", "/usr", "/usr",
        *(part for name in ("bin", "sbin", "lib") for part in ("--symlink", f"usr/{name}", f"/{name}")),
        *(("--symlink", "usr/lib64", "/lib64") if Path("/usr/lib64").is_dir() else ()),
        *(part for name in _ETC for part in ("--ro-bind-try", f"/etc/{name}", f"/etc/{name}")),
        *(part for name in ("passwd", "group") for part in ("--ro-bind", str(_OWN_ETC / name), f"/etc/{name}")),
        "--proc", "/proc", "--dev", "/dev",
        "--perms", "1777", "--size", megabytes, "--tmpfs", "/tmp",  # noqa: S108
        "--perms", "700", "--size", megabytes, "--tmpfs", WORK,
        "--perms", "1777", "--size", megabytes, "--tmpfs", "/dev/shm",  # noqa: S108
        # The folders above hold everything it may write: what they stand in is closed
        "--remount-ro", "/", "--remount-ro", "/dev",
        "--chdir", WORK,
        "--json-status-fd", str(told),
        "--", sys.executable, "-I", "-S", str(INSIDE),
        str(limits.memory_mb), str(limits.processes), str(limits.files_mb), str(channel), str(left), str(gate), "--", *program,
    ]  # fmt: skip
