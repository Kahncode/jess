"""
A script that watches, on one text (tech §3.3): in the sandbox, with the text alone, no network and none of Jess's tools.

The text may have taken it over, so its answer is read as its type, or not at all, and an error is told by its kind.
"""

import json
import re

from pydantic import ValidationError

from jess.library.bench import Bench
from jess.library.checks import command
from jess.library.ruling import WATCH, impure, stands_on
from jess.library.tree import SCRIPTS, script_path
from jess.library.watching import Look, Seen
from jess.sandbox.client import Limits, Program
from shared.sandbox_frames import Reason

_LIMITS = Limits(seconds=30, memory_mb=512, files_mb=64)
_BESIDE = ".library/"
_MOST_ANSWER = 20_000
_ERROR = re.compile(r"^(?:[\w.]+\.)?([A-Z]\w{0,40}(?:Error|Exception))(?::|$)", re.MULTILINE | re.ASCII)


class CantTellError(Exception):
    """The script doesn't know this text, or fails on it: nobody knows whether what is waited for happened."""


async def run_watch(bench: Bench, name: str, code: bytes, given: Look) -> Seen:
    """Raises `CantTellError`, also for a text that isn't what the script was written for."""
    if not stands_on(WATCH, code) or any(impure(code, WATCH)):
        msg = "The script was changed, and does more than read what it is given"
        raise CantTellError(msg)
    files = {
        "library/__init__.py": b"",
        f"{SCRIPTS}__init__.py": b"",
        WATCH.path: WATCH.content(),
        script_path(name): code,
        "given.json": json.dumps(given.model_dump()).encode(),
    }
    program = Program(
        command("run", name, "alone"), {f"{_BESIDE}{path}": each for path, each in files.items()}, limits=_LIMITS
    )
    ended = await bench.run(program)
    if ended.reason is not Reason.FINISHED:
        msg = f"It was stopped at a limit: {ended.reason.value}"
        raise CantTellError(msg)
    if ended.exit_code != 0:
        names = _ERROR.findall(ended.err.decode("utf-8", "replace"))
        msg = f"It raised {names[-1]}" if names else "It failed"
        raise CantTellError(msg)
    said = ended.files.get(f"{_BESIDE}answer.json", b"")
    try:
        seen = Seen.model_validate_json(said if len(said) <= _MOST_ANSWER else b"")
    except ValidationError:
        msg = "What it gave isn't a Seen of library.watching"
        raise CantTellError(msg) from None
    if not seen.recognised:
        msg = "It didn't recognise the text"
        raise CantTellError(msg)
    return seen
