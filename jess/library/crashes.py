"""
Where a script broke, in words of code alone (D171): the kind of the error and the lines, never the error's own words.

`programs/run.py` leaves it as `broke.json`. What broke the script may have taken its program over, so nothing in that
file is repeated: each name is looked up among those there are, and each line is read from the library itself.
"""

import builtins
from collections.abc import Iterator
from dataclasses import dataclass
from typing import get_args

from pydantic import BaseModel, Field, ValidationError
from pydantic_core.core_schema import ErrorType

from jess.library.shapes import names_of
from jess.library.tree import Tree

BROKE = "broke.json"
_MOST_PLACES, _MOST_WRONG = 8, 10
_KNOWN = {name for name, each in vars(builtins).items() if isinstance(each, type) and issubclass(each, Exception)} | {
    "BadZipFile",
    "InvalidOperation",
    "JSONDecodeError",
    "ParseError",
    "ValidationError",
}
_WRONG = frozenset(get_args(ErrorType))
# No mistake of the script: Jess refused a call, or a service couldn't be reached
_NOT_ITS_OWN = frozenset(
    {
        "BrokenPipeError",
        "ConnectError",
        "ConnectTimeout",
        "ConnectionAbortedError",
        "ConnectionError",
        "ConnectionRefusedError",
        "ConnectionResetError",
        "HTTPError",
        "ReadTimeout",
        "RefusedError",
        "RemoteDisconnected",
        "SSLError",
        "TimeoutError",
        "URLError",
        "gaierror",
    }
)


@dataclass(frozen=True)
class Crash:
    # In a sentence
    said: str
    # The error's name, when it is one there is
    name: str | None = None
    # The library's lines it went through, the last where it broke
    places: tuple[str, ...] = ()
    # What didn't fit a type: "due: date_from_datetime_parsing"
    wrong: tuple[str, ...] = ()

    @property
    def lines(self) -> list[str]:
        return [self.said, *(f"- {each}" for each in (*self.places, *self.wrong))]


class _Wrong(BaseModel):
    at: list[str | int] = []
    type: str


class Broke(BaseModel):
    """What the program says of it: nobody believes it but for `reached`, where a lie only stops the script sooner."""

    error: str
    places: list[tuple[str, int]] = Field(default=[], max_length=1_000)
    wrong: list[_Wrong] = Field(default=[], max_length=1_000)
    # It may have reached a service, outside `jess.once`
    reached: bool = True


def read_broke(left: bytes) -> Broke | None:
    """None: the program ended without saying, as when it was killed."""
    try:
        return Broke.model_validate_json(left)
    except ValidationError:
        return None


def crash_of(broke: Broke, script: str, tree: Tree) -> Crash | None:
    """None: it isn't the script's own mistake, so there is nothing to mend in it."""
    if broke.error in _NOT_ITS_OWN:
        return None
    names = names_of(script, tree)
    name = broke.error if broke.error in _KNOWN | names else None
    places = tuple(_places(broke.places, tree))[-_MOST_PLACES:]
    wrong = tuple(dict.fromkeys(_wrong(each, names) for each in broke.wrong if each.type in _WRONG))[:_MOST_WRONG]
    return Crash(f"It raised {name}" if name else "It raised an error of a package", name, places, wrong)


def place(path: str, line: int, tree: Tree) -> str | None:
    """The line, as the library has it. None: there is none."""
    code = tree[path].decode("utf-8", "replace").splitlines() if path in tree else []
    return f"{path}, line {line}: {code[line - 1].strip()}" if 0 < line <= len(code) else None


def _places(said: list[tuple[str, int]], tree: Tree) -> Iterator[str]:
    yield from (found for path, line in said if (found := place(path, line, tree)) is not None)


def _wrong(wrong: _Wrong, names: frozenset[str]) -> str:
    at = ".".join("[]" if isinstance(each, int) else each if each in names else "(another name)" for each in wrong.at)
    return f"{at or 'the whole of it'}: {wrong.type}"
