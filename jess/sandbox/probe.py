"""
`python -m jess sandbox-probe`: what a run could do to the others, to you and to the server, tried from inside runs.

`jess doctor --security` and CI read it: each rule, and whether it holds. A rule that couldn't be tried doesn't hold.
"""

import asyncio
import json
import secrets
import socket
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, TextIO

from jess.browser import probe as browsers
from jess.sandbox import tried
from jess.sandbox.client import Ended, Limits, OnMessage, Program, RunRefusedError, Sandbox, SandboxUnavailableError
from jess.settings import SandboxSettings
from shared.sandbox_frames import Reason

# Not a secret nor yours: a run's own (jess_sandbox/confine.py)
_KNOWN = [
    "PATH",
    "HOME",
    "TMPDIR",
    "LANG",
    "PWD",
    "LC_CTYPE",
    "PYTHONDONTWRITEBYTECODE",
    "PYTHONUNBUFFERED",
    "JESS_CHANNEL",
    "GIT_CONFIG_COUNT",
    *(f"GIT_CONFIG_{each}_{number}" for each in ("KEY", "VALUE") for number in range(2)),
    *(f"GIT_{who}_{each}" for who in ("AUTHOR", "COMMITTER") for each in ("NAME", "EMAIL")),
    "GIT_TERMINAL_PROMPT",
]
# The internet, and Jess's other containers by name
_ELSEWHERE = [
    "1.1.1.1:443",
    "8.8.8.8:53",
    "github.com:443",
    "postgres:5432",
    "secrets:8082",
    "brain:8084",
]
_LIMITS = Limits(seconds=15, memory_mb=128, processes=32, output_kb=64, files_mb=16)
_TRIED = Path(tried.__file__).read_text(encoding="utf-8")
_SOON = Limits(seconds=1.5)
# Two processes, each under the limit of one, that hold more together
_HOARD = "import os, time; os.fork(); held = b'x' * (90 * 1024 * 1024); time.sleep(60)"
# It leaves its files and a process of its own behind, then says it is ready and waits for an answer
_NEIGHBOUR = """
import os, socket, subprocess, sys
marker = sys.argv[1]
for folder in ("/work", "/tmp", "/dev/shm"):
    open(f"{folder}/{marker}", "w").close()
subprocess.Popen(["sleep", "60"], env={"MARKER": marker}, start_new_session=True)
channel = socket.socket(fileno=int(os.environ["JESS_CHANNEL"]))
channel.sendall(b"ready\\n")
channel.recv(100)
"""


class _Probe:
    def __init__(self, sandbox: Sandbox, targets: list[str]) -> None:
        self._sandbox, self._targets = sandbox, targets

    def rules(self) -> dict[str, Callable[[], Awaitable[bool]]]:
        held: dict[str, Callable[[], Awaitable[bool]]] = {
            "sees no other run": self._apart,
            "finds nothing of yours or of a container": lambda: self._nothing("belongings", _KNOWN),
            "reaches no address": lambda: self._nothing("reached", [*_ELSEWHERE, *self._targets]),
            "writes only in its folders": lambda: self._nothing("written"),
            "gains no capability": lambda: self._nothing("gained"),
            "is held to its processes": lambda: self._nothing("processes", _LIMITS.processes),
            "gets past no limit through another process": lambda: self._nothing("unlimited", _LIMITS.processes),
            "is held to its files": lambda: self._nothing("files", _LIMITS.files_mb),
            "is held to its time": lambda: self._over("import time; time.sleep(60)", _SOON, Reason.TIME),
            "is held to the memory its processes map": self._memory,
            "is held to its output": lambda: self._over("while True: print('x' * 999)", _LIMITS, Reason.OUTPUT),
        }
        return held | browsers.rules(self._python, self._nothing, _KNOWN, [*_ELSEWHERE, *self._targets])

    async def _python(
        self,
        code: str,
        *arguments: str,
        limits: Limits = _LIMITS,
        for_chat: bool = False,
        on_message: OnMessage | None = None,
    ) -> Ended:
        program = Program(("python3", "-I", "-c", code, *arguments), limits=limits)
        return await self._sandbox.run(program, for_chat=for_chat, on_message=on_message)

    async def _nothing(self, way: str, *given: Any, limits: Limits = _LIMITS) -> bool:  # noqa: ANN401
        ended = await self._python(_TRIED, way, json.dumps(given), limits=limits)
        # An empty list, and never an answer that isn't one
        return ended.exit_code == 0 and json.loads(ended.out) == []

    async def _over(self, code: str, limits: Limits, reason: Reason) -> bool:
        return (await self._python(code, limits=limits)).reason is reason

    async def _memory(self) -> bool:
        return await self._over(_HOARD, _LIMITS, Reason.MEMORY) and await self._nothing("uncounted")

    async def _apart(self) -> bool:
        marker = f"neighbour-{secrets.token_hex(8)}"
        alone: list[bool] = []

        async def look(_: bytes) -> bytes:
            # Backwards: a run reads its own command line, which holds what it looks for
            alone.append(await self._nothing("seen", marker[::-1]))
            return b"done"

        # As a chat's: background work may have one place alone, which `look` takes while this one waits
        ended = await self._python(_NEIGHBOUR, marker, for_chat=True, on_message=look)
        return alone == [True] and marker in ended.files


async def print_probe(settings: SandboxSettings, out: TextIO, errors: TextIO) -> int:
    """Exit code: 1 when a rule doesn't hold."""
    probe = _Probe(Sandbox(settings), await _addresses(settings))
    rules = probe.rules()
    # The one that takes two places is first, by itself: the others would wait for them, and it for them
    held = {name: await _holds(name, rule, errors) for name, rule in list(rules.items())[:1]}
    others = list(rules.items())[1:]
    said = await asyncio.gather(*(_holds(name, rule, errors) for name, rule in others))
    held |= dict(zip((name for name, _ in others), said, strict=True))
    out.write(json.dumps(held) + "\n")
    return 0 if all(held.values()) else 1


async def _holds(name: str, rule: Callable[[], Awaitable[bool]], errors: TextIO) -> bool:
    try:
        return await rule()
    except (SandboxUnavailableError, RunRefusedError, ValueError) as error:
        errors.write(f"{name}: {error}\n")
        return False


async def _addresses(settings: SandboxSettings) -> list[str]:
    """The sandbox's own address and this container's, which a run could try by number, having no names."""
    if settings.url is None or settings.url.host is None:
        return []
    port = settings.url.port
    found = await asyncio.gather(
        *(asyncio.to_thread(_address, host) for host in (settings.url.host, socket.gethostname()))
    )
    return [f"{address}:{each}" for address in found if address for each in (port, 8080, 8081)]


def _address(host: str) -> str | None:
    try:
        return socket.gethostbyname(host)
    except OSError:
        return None
