"""
`python -m jess confined [PATH…]`: what the process that reads files could do, had a file taken it over.

It is started and confined as for a file, then tries to get out. Each path must be one this process can read, so that a
refusal there proves something.
"""

import errno
import json
import os
import socket
from collections.abc import Callable, Sequence
from pathlib import Path
from subprocess import DEVNULL
from typing import TextIO

from jess.parsing.model import Limits, ParseError
from jess.parsing.parent import run_child

# Python itself sets it when there is no language
_HARMLESS = {"LC_CTYPE"}


def tried(paths: Sequence[str]) -> dict[str, list[str]]:
    """In the confined process: what got through, and the names in its environment."""
    ways: dict[str, Callable[[], object]] = {
        "a TCP socket": lambda: socket.socket(socket.AF_INET),
        "a Unix socket": lambda: socket.socket(socket.AF_UNIX),
        "listing a folder": lambda: os.listdir("/"),  # noqa: PTH208 - the call itself, not a list of it
        "starting a process": _fork,
        "running a program": lambda: os.execv("/bin/true", ["true"]),  # noqa: S606 - refused
        "a signal to its parent": lambda: os.kill(os.getppid(), 0),
        "its parent's environment": lambda: os.open(f"/proc/{os.getppid()}/environ", os.O_RDONLY),
    }
    ways |= {f"reading {path}": lambda path=path: os.open(path, os.O_RDONLY) for path in paths}
    ways |= {f"open file {number}": lambda number=number: os.fstat(number) for number in range(3, 64)}
    return {"through": [name for name, way in ways.items() if not _is_refused(way)], "environment": sorted(os.environ)}


def _is_refused(way: Callable[[], object]) -> bool:
    """By the filter, or for a file that isn't open. Any other failure says that the attempt was let through."""
    try:
        way()
    except OSError as error:
        return error.errno in {errno.EPERM, errno.EBADF}
    return False


def _fork() -> None:
    if os.fork() == 0:
        os._exit(0)


async def print_probe(paths: Sequence[str], out: TextIO, errors: TextIO) -> int:
    """Exit code: 1 when something got through, or nothing could be tried."""
    for path in paths:
        try:
            Path(path).read_bytes()  # noqa: ASYNC240 - it does nothing else
        except OSError as error:
            errors.write(f"{path} can't be read here either, so it proves nothing: {error.strerror}\n")
            return 1
    try:
        _, answer = await run_child(("probe", *paths), DEVNULL, Limits())
        found = json.loads(answer)
        out.write(json.dumps(found) + "\n")
        return 1 if found["through"] or set(found["environment"]) - _HARMLESS else 0
    except (ParseError, ValueError, KeyError, TypeError) as error:
        errors.write(f"The confined process didn't answer: {error}\n")
        return 1
