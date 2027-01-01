"""
What sets a planning rule, and a script that watches for something, apart from any other (tech §3.3, §3.6).

Read from its code, without running it. Each takes and gives what a module of Jess's own says (`library/planning.py`,
`library/watching.py`), and answers from that alone: no tool, no network, no clock and no chance. It stands on no shared
module either, so its one file is all there is of it. The sandbox is what confines it: this keeps its answers the same
for the same input.
"""

import ast
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from jess.library.graph import parsed


@dataclass(frozen=True)
class Contract:
    """A module of Jess's own that goes beside the scripts which stand on it."""

    # In `skills/`, as scripts import it
    path: str
    module: str
    # What such a script is
    what: str

    def content(self) -> bytes:
        return (Path(__file__).parent / self.path.rpartition("/")[2]).read_bytes()


RULE = Contract("library/planning.py", "library.planning", "a planning rule")
WATCH = Contract("library/watching.py", "library.watching", "a script that watches")
CONTRACTS = (RULE, WATCH)
_MAY_IMPORT = frozenset(
    {
        "bisect",
        "calendar",
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "fractions",
        "functools",
        "itertools",
        "math",
        "operator",
        "pydantic",
        "re",
        "string",
        "typing",
    }
)
# The clock, by any of its names, and what reaches outside or changes from one process to the next
_NEVER = frozenset({"now", "today", "utcnow", "fromtimestamp", "utcfromtimestamp"})
_NEVER_CALLED = frozenset(
    {"__import__", "compile", "eval", "exec", "getattr", "globals", "hash", "id", "input", "locals", "open", "vars"}
)


def stands_on(contract: Contract, content: bytes) -> bool:
    return contract.module in _imports(content)


def is_rule(content: bytes) -> bool:
    return stands_on(RULE, content)


def beside(modules: Iterable[bytes]) -> dict[str, bytes]:
    """What goes beside these modules, by its path: the contracts they stand on."""
    named = frozenset[str]().union(*map(_imports, modules))
    return {each.path: each.content() for each in CONTRACTS if each.module in named}


def wrong_rule(content: bytes) -> Iterator[str]:
    """What it may not do, standing on a contract. Nothing for a script that stands on none."""
    found = next((each for each in CONTRACTS if stands_on(each, content)), None)
    if found is not None:
        yield from impure(content, found)


def impure(content: bytes, contract: Contract, also: frozenset[str] = frozenset()) -> Iterator[str]:
    """`also`: what it may import beside, as its tests do."""
    if (code := parsed(content)) is None:
        return
    if beyond := sorted(_imports(content) - _MAY_IMPORT - {contract.module} - also):
        yield (
            f"it imports {', '.join(beyond)}: {contract.what} stands on {contract.module}, pydantic and plain Python"
            " alone, with no tool, network, clock or chance"
        )
    names = {each.id for each in ast.walk(code) if isinstance(each, ast.Name) and isinstance(each.ctx, ast.Load)}
    named = {each.attr for each in ast.walk(code) if isinstance(each, ast.Attribute)}
    if used := sorted((names & _NEVER_CALLED) | (named & _NEVER) | {each for each in named if each.startswith("__")}):
        yield f"it uses {', '.join(used)}: {contract.what} answers from what it is given alone, the same each time"


def _imports(content: bytes) -> set[str]:
    """The modules it names: those of the library whole, any other by its first part."""
    found: set[str] = set()
    code = parsed(content)
    for each in ast.walk(code) if code is not None else ():
        if isinstance(each, ast.Import):
            found |= {alias.name for alias in each.names}
        elif isinstance(each, ast.ImportFrom):
            module = "." * each.level + (each.module or "")
            found |= {f"{module}.{alias.name}" for alias in each.names} if module == "library" else {module}
    return {name if name.startswith("library") else name.split(".")[0] or "." for name in found}
