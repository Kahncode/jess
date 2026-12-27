"""Starting the process that reads a file, holding it to its limits, and checking what it says."""

import asyncio
import json
import math
import signal
import sys
from asyncio.subprocess import DEVNULL, PIPE, Process
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import IO
from weakref import WeakKeyDictionary

from pydantic import ValidationError

from jess.parsing.model import Limits, Parsed, ParseError, Problem, Reply

# The worker has room for its own work beside two
_AT_ONCE = 2
_CHUNK = 256 * 1024
# Isolated: neither the folder it starts in nor a variable adds code to it
CHILD = ("-I", "-B", "-m", "jess.parsing.child")

_slots: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()


async def parse(path: Path, limits: Limits = Limits()) -> Parsed:  # noqa: B008 - frozen
    """
    What is in the file, by its content alone. Two are read at once, the others wait.

    Raises `ParseError`, which says why it can't be read, and `FileNotFoundError`.
    """
    with await asyncio.to_thread(path.open, "rb") as file:
        code, answer = await run_child(("read",), file, limits)
    try:
        reply = Reply.model_validate_json(answer)
    except ValidationError:
        raise ParseError(_ended(code)) from None
    if reply.problem is not None:
        raise ParseError(reply.problem)
    if reply.parsed is None or code != 0:
        raise ParseError(_ended(code))
    # It counted already, unless what is in the file took it over
    if sum(len(each.text) for each in reply.parsed.parts) > limits.characters:
        raise ParseError(Problem.TOO_MUCH_INSIDE)
    if sum(each.picture is not None for each in reply.parsed.parts) > limits.pictures:
        raise ParseError(Problem.TOO_MANY_PAGES)
    return reply.parsed


def _ended(code: int) -> Problem:
    """The kernel stops one past its time on the processor, and, of the container, this one first without memory left."""
    by_signal = {-signal.SIGXCPU: Problem.TOOK_TOO_LONG, -signal.SIGKILL: Problem.TOO_MUCH_MEMORY}
    return by_signal.get(code, Problem.STOPPED)


async def run_child(asked: Sequence[str], file: IO[bytes] | int, limits: Limits) -> tuple[int, bytes]:
    """Its exit code and all it wrote. Nothing of it is left once this returns or raises."""
    if sys.platform != "linux":
        raise ParseError(Problem.CANT_CONFINE)
    slots = _slots.setdefault(asyncio.get_running_loop(), asyncio.Semaphore(_AT_ONCE))
    async with slots:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            *CHILD,
            json.dumps(asdict(limits)),
            *asked,
            stdin=file,
            stdout=PIPE,
            stderr=DEVNULL,
            env={},
            cwd="/",
        )
        try:
            async with asyncio.timeout(limits.seconds):
                answer = await _all_of(process, limits.output_bytes)
                return await process.wait(), answer
        except TimeoutError:
            raise ParseError(Problem.TOOK_TOO_LONG) from None
        finally:
            if process.returncode is None:
                process.kill()
            await process.wait()


async def _all_of(process: Process, most: int) -> bytes:
    assert process.stdout is not None  # noqa: S101 - it is a pipe
    answer = bytearray()
    while chunk := await process.stdout.read(_CHUNK):
        answer += chunk
        if len(answer) > most:
            raise ParseError(Problem.TOO_MUCH_INSIDE)
    return bytes(answer)


def cpu_seconds(limits: Limits) -> int:
    return math.ceil(limits.seconds) + 1
