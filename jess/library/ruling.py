"""
What sets a planning rule apart from any other script (tech §3.6), read from its code without running it.

A rule takes and gives what `library/planning.py` says, and answers from that alone: no tool, no network, no clock and
no chance. It stands on no shared module either, so its one file is all of the rule you said yes to. The sandbox is what
confines it: this keeps its answers the same for the same input.
"""

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

from jess.library.graph import parsed

# In `skills/`, as scripts import it
PATH = "library/planning.py"
MODULE = "library.planning"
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
        MODULE,
    }
)
# The clock, by any of its names, and what reaches outside or changes from one process to the next
_NEVER = frozenset({"now", "today", "utcnow", "fromtimestamp", "utcfromtimestamp"})
_NEVER_CALLED = frozenset(
    {"__import__", "compile", "eval", "exec", "getattr", "globals", "hash", "id", "input", "locals", "open", "vars"}
)


@cache
def contract() -> bytes:
    return (Path(__file__).parent / "planning.py").read_bytes()


def is_rule(content: bytes) -> bool:
    return MODULE in _imports(content)


def wrong_rule(content: bytes) -> Iterator[str]:
    """What it may not do as a rule. Nothing for a script that is none."""
    if not is_rule(content) or (code := parsed(content)) is None:
        return
    if beyond := sorted(_imports(content) - _MAY_IMPORT):
        yield (
            f"it imports {', '.join(beyond)}: a planning rule stands on {MODULE}, pydantic and plain Python alone, with"
            " no tool, network, clock or chance"
        )
    names = {each.id for each in ast.walk(code) if isinstance(each, ast.Name) and isinstance(each.ctx, ast.Load)}
    named = {each.attr for each in ast.walk(code) if isinstance(each, ast.Attribute)}
    if used := sorted((names & _NEVER_CALLED) | (named & _NEVER) | {each for each in named if each.startswith("__")}):
        yield f"it uses {', '.join(used)}: a planning rule answers from what it is given alone, the same each time"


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
