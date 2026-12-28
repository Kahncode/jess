"""
What a module of the library says of itself, read from its code without running it.

    \"\"\"Adds up a column of a table.\"\"\"

    NEEDS = Needs(packages=("openpyxl>=3.1",))

    class Given(BaseModel): ...
    class Answer(BaseModel): ...
    def run(given: Given) -> Answer: ...
"""

import ast
from collections.abc import Iterator
from dataclasses import dataclass

from jess.library.graph import imported, parsed
from jess.library.tree import Tree, is_module, is_script, is_test, script_name, test_of

# Bytes: each is in the index that every conversation reads (tech §4.6)
DESCRIPTION_MAX = 160
_NEEDS = ("packages", "tools", "hosts", "keys")


@dataclass(frozen=True)
class Needs:
    packages: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ()
    keys: tuple[str, ...] = ()


class BadNeedsError(Exception):
    pass


def description_of(content: bytes) -> str:
    """The first paragraph of its docstring, on one line."""
    code = parsed(content)
    said = (ast.get_docstring(code) or "") if code is not None else ""
    return " ".join(said.split("\n\n")[0].split())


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
    if not isinstance(value, ast.Call) or value.args or not {each.arg for each in value.keywords} <= set(_NEEDS):
        msg = f"NEEDS is written Needs({', '.join(f'{name}=(…,)' for name in _NEEDS)}), with texts alone"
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


def packages_of(tree: Tree) -> tuple[str, ...]:
    """What the library's modules need of the package index, as they say it."""
    said = {each for path, content in tree.items() if is_module(path) for each in needs_of(content).packages}
    return tuple(sorted(said))


def misshapen(tree: Tree) -> list[str]:
    """What is wrong with the shape of the library, before anything runs. Empty: nothing."""
    return [f"{path}: {problem}" for path in sorted(filter(is_module, tree)) for problem in _problems(path, tree)]


def _problems(path: str, tree: Tree) -> Iterator[str]:
    if (code := parsed(tree[path])) is None:
        yield "it isn't valid Python"
        return
    yield from _misplaced(path, tree)
    if is_test(path):
        return
    if test_of(path) not in tree:
        yield f"it has no tests: write them in {test_of(path)}"
    yield from _undeclared(tree[path])
    there = {each.name for each in code.body if isinstance(each, ast.ClassDef | ast.FunctionDef)}
    if is_script(path) and (missing := {"Given", "Answer", "run"} - there):
        yield f"a script defines Given, Answer and run(given: Given) -> Answer: {', '.join(sorted(missing))} missing"


def _misplaced(path: str, tree: Tree) -> Iterator[str]:
    """What it imports that isn't there, or that it may not import."""
    for each in sorted(imported(path, tree)):
        if each not in tree:
            yield f"it imports {each}, which isn't there"
        elif is_script(each) and test_of(each) != path:
            yield f"it imports the script {script_name(each)}: what two scripts need goes in library/shared/"


def _undeclared(content: bytes) -> Iterator[str]:
    """What it should say of itself."""
    try:
        needs = needs_of(content)
    except BadNeedsError as error:
        yield str(error)
    else:
        if needs.tools or needs.hosts or needs.keys:
            yield "a script can't use tools, hosts or keys yet: data goes in, and data comes out"
    if not (said := description_of(content)):
        yield "its docstring must say in plain words what it does"
    elif len(said.encode()) > DESCRIPTION_MAX:
        yield f"its docstring's first paragraph is over {DESCRIPTION_MAX} bytes: every conversation reads it"
