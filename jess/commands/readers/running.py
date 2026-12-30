"""
A reader on one file (tech §2.9): in the sandbox, with the file alone, no network and none of Jess's tools.

The file may have taken it over, so its text is checked as any parser's is. Of a failure only what code knows is told:
the limit it met, or the kind of the error and the line of the script, never the error's own words, which may be the
file's.
"""

import builtins
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError

from jess.library.bench import Bench
from jess.library.checks import command
from jess.library.needing import Needs, all_needs
from jess.library.tree import Tree, script_path
from jess.parsing import Limits as ParsingLimits
from jess.parsing import ParseError
from jess.parsing.budget import Budget
from jess.parsing.model import MEGABYTE, Problem
from jess.sandbox.client import Ended, Limits, Program
from shared.sandbox_frames import Reason

# As for the kinds Jess reads itself (`jess.parsing`)
_OURS = ParsingLimits()
_MOST_PARTS = 10_000
# The sandbox's own most (jess_sandbox/asked.py)
_MOST_FILES_MB = 512
_BESIDE, _FILE = ".library/", "file"
_BY_REASON = {
    Reason.TIME: Problem.TOOK_TOO_LONG,
    Reason.MEMORY: Problem.TOO_MUCH_MEMORY,
    Reason.OUTPUT: Problem.TOO_MUCH_INSIDE,
    Reason.FILES: Problem.TOO_MUCH_INSIDE,
}
_ERRORS = {name for name, each in vars(builtins).items() if isinstance(each, type) and issubclass(each, Exception)} | {
    "BadZipFile",
    "ParseError",
    "ValidationError",
}
_ERROR = re.compile(r"^(?:[\w.]+\.)?(\w+)(?::|$)", re.MULTILINE | re.ASCII)


class _Part(BaseModel):
    place: str
    text: str


class _Answer(BaseModel):
    parts: list[_Part] = Field(max_length=_MOST_PARTS)


class ReaderFailedError(Exception):
    """`why`: for the run that writes readers, in words of code alone. `problem`: a limit it met."""

    def __init__(self, why: str, problem: Problem = Problem.STOPPED) -> None:
        super().__init__(why)
        self.why, self.problem = why, problem


@dataclass(frozen=True)
class Reader:
    name: str
    # The library it is in, which passed its checks, and what is installed for it
    tree: Tree
    packages: Mapping[str, bytes]

    @property
    def path(self) -> str:
        return script_path(self.name)

    @property
    def is_apart(self) -> bool:
        """It takes data and gives data (tech §4.6): a script that asks for more is no reader, whatever its name."""
        needs = all_needs(self.path, self.tree)
        return needs == Needs(packages=needs.packages)


async def run_reader(bench: Bench, reader: Reader, content: bytes) -> list[tuple[str, str]]:
    """The file's text, by parts with where each is. Raises `ReaderFailedError`, also when it finds none."""
    if not reader.is_apart:
        why = "A reader has no tool, host or key"
        raise ReaderFailedError(why)
    beside = {**reader.packages, **reader.tree, "given.json": json.dumps({"file": _FILE}).encode()}
    files = {_FILE: content, **{f"{_BESIDE}{path}": each for path, each in beside.items()}}
    # The files are in its folder too, whole, beside what it may unpack
    room = sum(map(len, files.values())) // MEGABYTE + _OURS.unpacked_bytes // MEGABYTE
    limits = Limits(
        seconds=_OURS.seconds,
        memory_mb=_OURS.memory_bytes // MEGABYTE,
        files_mb=min(room, _MOST_FILES_MB),
    )
    ended = await bench.run(Program(command("run", reader.name, "alone"), files, limits=limits))
    return _parts(ended, reader)


def _parts(ended: Ended, reader: Reader) -> list[tuple[str, str]]:
    if ended.reason is not Reason.FINISHED:
        why = f"It was stopped at a limit: {ended.reason.value}"
        raise ReaderFailedError(why, _BY_REASON.get(ended.reason, Problem.STOPPED))
    if ended.exit_code != 0:
        raise ReaderFailedError(_error(ended.err.decode("utf-8", "replace"), reader))
    said = ended.files.get(f"{_BESIDE}answer.json", b"")
    if len(said) > _OURS.output_bytes:
        why = "It gave too much text"
        raise ReaderFailedError(why, Problem.TOO_MUCH_INSIDE)
    budget = Budget(_OURS)
    try:
        for each in _Answer.model_validate_json(said).parts:
            budget.text(each.place, each.text)
    except ValidationError:
        why = f"What it gave isn't an Answer of {_MOST_PARTS} parts at most, each with its place and text"
        raise ReaderFailedError(why) from None
    except ParseError:
        why = f"It gave more than {_OURS.characters} characters"
        raise ReaderFailedError(why, Problem.TOO_MUCH_INSIDE) from None
    if not budget.parts:
        why = "It found no text in the file"
        raise ReaderFailedError(why)
    return [(each.label, each.text) for each in budget.parts]


def _error(printed: str, reader: Reader) -> str:
    """The kind of the error, of those there are, and the line of the script, as the script has it."""
    names = [each for each in _ERROR.findall(printed) if each in _ERRORS]
    said = f"It raised {names[-1]}" if names else "It failed"
    lines = reader.tree[reader.path].decode().splitlines()
    places = re.findall(rf'/{re.escape(_BESIDE + reader.path)}", line (\d{{1,6}})', printed, re.ASCII)
    numbers = [number for each in places if 0 < (number := int(each)) <= len(lines)]
    return f"{said} at this line: {lines[numbers[-1] - 1].strip()}" if numbers else said
