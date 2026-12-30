"""The shipped deploy/home-exit/start.sh running on this machine, with stand-ins for Tailscale (`fake.py`)."""

import ctypes
import json
import os
import random
import select
import signal
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tests.fake_tailscale.fake import HOME, SERVER

_WAIT_SECONDS = 15
# Of <sys/inotify.h>: a file closed after a write, moved away or here, made, or deleted
_CHANGES = 0x8 | 0x40 | 0x80 | 0x100 | 0x200
START = Path(__file__).parents[2] / "deploy" / "home-exit" / "start.sh"
TAGGED, UNTAGGED = "tskey-auth-tagged-invented", "tskey-auth-untagged-invented"
__all__ = ["HOME", "SERVER", "TAGGED", "UNTAGGED", "HomeExitContainer", "home_exit"]


class Changes:
    """What Linux says of each change in some folders, from the start: none is missed between a look and a wait."""

    def __init__(self, *folders: Path) -> None:
        system = ctypes.CDLL(None, use_errno=True)
        self._events = system.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        for folder in folders:
            if system.inotify_add_watch(self._events, os.fsencode(folder), _CHANGES) < 0:
                raise OSError(ctypes.get_errno(), "can't watch", str(folder))

    def wait(self, seconds: float) -> bool:
        """For the next one. False: none came."""
        if not select.select([self._events], [], [], max(seconds, 0))[0]:
            return False
        os.read(self._events, 65536)
        return True

    def close(self) -> None:
        os.close(self._events)


@dataclass
class HomeExitContainer:
    """The container's folders, and where its door is."""

    folder: Path
    # An address of this machine that no other test has: the ports are the shipped ones
    door: str = field(default_factory=lambda: "127." + ".".join(str(random.randint(3, 250)) for _ in range(3)))  # noqa: S311
    _tailnet: dict[str, Any] = field(default_factory=dict)
    # While it runs
    _changes: Changes | None = None

    @property
    def desk(self) -> Path:
        return self.folder / "desk"

    def tailnet(self, **changes: object) -> None:
        """Change the tailnet, by the names of `fake.TAILNET`."""
        self._tailnet |= changes
        new = self.folder / "tailnet" / "new"
        new.write_text(json.dumps(self._tailnet), encoding="utf-8")
        new.replace(new.with_name("tailnet.json"))

    def forwarded(self) -> list[tuple[str, str]]:
        """Each request that went out: from `home` or `server`, and to where."""
        file = self.folder / "tailnet" / "forwarded"
        lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
        return [(each["by"], each["to"]) for each in map(json.loads, lines)]

    def give(self, name: str, content: str) -> None:
        """As `secrets` does."""
        new = self.desk / f".{name}"
        new.write_text(content, encoding="utf-8")
        new.replace(self.desk / name)

    def choose(self) -> None:
        """Join, and take the computer at home."""
        self.give("key", TAGGED)
        self.until(lambda: not (self.desk / "key").exists())
        self.give("choice", HOME)
        self.until((self.desk / "answered").exists)

    def door_is_open(self) -> bool:
        return any((self.folder / "tailnet").glob("door-*"))

    def until(self, there: Callable[[], bool]) -> None:
        """Look again at each change in the desk or the tailnet, where all that is waited for is a file."""
        ends = time.monotonic() + _WAIT_SECONDS
        while not there():
            assert self._changes, "it doesn't run"
            assert self._changes.wait(ends - time.monotonic()), self.log()

    def log(self) -> str:
        return (self.folder / "log").read_text(encoding="utf-8")

    @contextmanager
    def running(self) -> Iterator[subprocess.Popen[bytes]]:
        """The script, ten times as fast. Its folders stay, so it can start again."""
        script = START.read_text(encoding="utf-8")
        for shipped, here in (
            # First: the other folders may be in this machine's
            ("/tmp/", f"{self.folder}/tmp/"),  # noqa: S108 - the container's own
            ("/run/jess/home-exit", self.desk),
            ("/var/lib/tailscale", self.folder / "state"),
            ("192.0.2.3", self.door),
            ("127.0.0.1", self.door),
            ("sleep 1\n", "sleep 0.1\n"),
        ):
            assert shipped in script
            script = script.replace(shipped, str(here))
        path = f"{Path(__file__).with_name('bin')}:{os.environ['PATH']}"
        # Of one that was killed
        for door in (self.folder / "tailnet").glob("door-*"):
            door.unlink()
        environment = {"PATH": path, "FAKE_TAILNET": str(self.folder / "tailnet")}
        with (
            closing(Changes(self.desk, self.folder / "tailnet")) as self._changes,
            (self.folder / "log").open("ab") as log,
            subprocess.Popen(  # noqa: S603 - the shipped script
                ["/bin/sh", "-c", script], env=environment, stdout=log, stderr=log, start_new_session=True
            ) as process,
        ):
            try:
                self.until((self.desk / "status.json").exists)
                yield process
            finally:
                process.terminate()
                try:
                    process.wait(15)
                finally:
                    # What a connection still open left
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)


@contextmanager
def home_exit(folder: Path) -> Iterator[HomeExitContainer]:
    """Running, in no tailnet yet. The folder's path has no space: the shipped paths have none."""
    for name in ("desk", "state", "tmp", "tailnet"):
        (folder / name).mkdir(parents=True)
    container = HomeExitContainer(folder)
    with container.running():
        yield container
