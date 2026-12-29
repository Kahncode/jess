"""
What a module of the library needs beside it, as its `NEEDS` says, read from its code without running it (tech §4.6).

    NEEDS = Needs(tools=("mail_find",), hosts=("api.ledgerly.example",), keys=("Ledgerly",))

A script has what it says itself, and what the shared modules it stands on say. With any of Jess's tools it reaches the
hosts you allowed among those it names, and without one, any public host it names, or any address at all (D167).
"""

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass, fields

from pydantic import TypeAdapter, ValidationError

from jess.library.graph import imported, parsed
from jess.library.tree import Tree, is_script
from shared.secrets_contract import Host

# In place of a host: any public address, for a script with none of Jess's tools
ANYWHERE = "*"
_HOST = TypeAdapter[str](Host)
# A tool of a server you connected ends with a part of its id (`jess.tools.services`)
_OF_A_SERVICE = re.compile(r"[a-z0-9_]{1,60}_[0-9a-f]{8}")
_TOOLBOX = "library.jess"


@dataclass(frozen=True)
class Needs:
    packages: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ()
    keys: tuple[str, ...] = ()


_NAMES = tuple(each.name for each in fields(Needs))


class BadNeedsError(Exception):
    pass


def needs_of(content: bytes) -> Needs:
    """Its `NEEDS`. Raises `BadNeedsError` when they aren't written out: nobody runs it to find out."""
    code = parsed(content)
    for each in code.body if code is not None else ():
        targets = (
            each.targets if isinstance(each, ast.Assign) else [each.target] if isinstance(each, ast.AnnAssign) else []
        )
        if any(isinstance(target, ast.Name) and target.id == "NEEDS" for target in targets):
            return _read(each.value)  # pyright: ignore[reportAttributeAccessIssue] - an assignment has one
    return Needs()


def _read(value: ast.expr | None) -> Needs:
    if not isinstance(value, ast.Call) or value.args or not {each.arg for each in value.keywords} <= set(_NAMES):
        msg = f"NEEDS is written Needs({', '.join(f'{name}=(…,)' for name in _NAMES)}), with texts alone"
        raise BadNeedsError(msg)
    found: dict[str, tuple[str, ...]] = {}
    for each in value.keywords:
        try:
            said = ast.literal_eval(each.value)
        except ValueError:
            said = None
        if not isinstance(said, tuple | list) or not all(isinstance(one, str) for one in said):
            msg = f"NEEDS: {each.arg} is a tuple of texts, written out"
            raise BadNeedsError(msg)
        found[str(each.arg)] = tuple(said)
    return Needs(**found)


def stands_on(path: str, tree: Tree) -> frozenset[str]:
    """The module, and all it imports of the library, however far."""
    found, left = set[str](), [path]
    while left:
        if (each := left.pop()) not in found and each in tree:
            found.add(each)
            left += imported(each, tree)
    return frozenset(found)


def all_needs(path: str, tree: Tree) -> Needs:
    """Its own, with those of the shared modules it stands on: what it may use when it runs."""
    each = [needs_of(tree[one]) for one in sorted(stands_on(path, tree))]
    return Needs(**{name: tuple(sorted({said for one in each for said in getattr(one, name)})) for name in _NAMES})


def wrong_needs(path: str, tree: Tree) -> Iterator[str]:
    needs = needs_of(tree[path])
    yield from (f"no script can have the tool {each}" for each in needs.tools if not _is_a_tool(each))
    yield from (f"{each} isn't a host, such as api.example.com" for each in needs.hosts if not _is_a_host(each))
    if undeclared := sorted(_uses(tree[path]) - {*needs.tools}):
        yield f"it uses {', '.join(undeclared)}: name them in NEEDS, in tools"
    if not is_script(path):
        return
    whole = all_needs(path, tree)
    if ANYWHERE in whole.hosts and (whole.tools or whole.keys or len(whole.hosts) > 1):
        yield f'"{ANYWHERE}" is for a script with none of Jess\'s tools, no key and no other host'
    if len(whole.keys) > 1 or (whole.keys and not whole.hosts):
        yield "a script uses one key at most, at the hosts it names"


def _is_a_host(said: str) -> bool:
    try:
        return said == ANYWHERE or _HOST.validate_python(said) == said
    except ValidationError:
        return False


def _is_a_tool(name: str) -> bool:
    from jess.tools.in_scripts import may_be_in_scripts  # noqa: PLC0415 - the tools use the library
    from jess.tools.registry import TOOLS  # noqa: PLC0415

    return may_be_in_scripts(name) and (name in TOOLS or _OF_A_SERVICE.fullmatch(name) is not None)


def _uses(content: bytes) -> set[str]:
    """The tools it takes from `library.jess` by name."""
    from jess.tools.registry import TOOLS  # noqa: PLC0415 - as above

    code = parsed(content)
    names = {
        alias.name
        for each in (ast.walk(code) if code is not None else ())
        if isinstance(each, ast.ImportFrom) and each.module == _TOOLBOX
        for alias in each.names
    }
    return names & TOOLS.keys()
