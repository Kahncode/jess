"""Who uses what in the library, from its imports: a change runs the tests of all that depends on it (tech §4.6)."""

import ast
from collections.abc import Collection

from jess.library.tree import LOCK, PROJECT, Tree, is_module, is_test, test_of


def parsed(content: bytes) -> ast.Module | None:
    """None: it isn't Python."""
    try:
        return ast.parse(content)
    except SyntaxError, ValueError, RecursionError, MemoryError:
        return None


def imported(path: str, tree: Tree) -> frozenset[str]:
    """The library's files that this one imports, there or not."""
    if (code := parsed(tree[path])) is None:
        return frozenset()
    package = path.rpartition("/")[0].split("/")
    names: set[str] = set()
    for each in ast.walk(code):
        if isinstance(each, ast.Import):
            names.update(alias.name for alias in each.names)
        elif isinstance(each, ast.ImportFrom):
            above = package[: len(package) - each.level + 1] if each.level else []
            module = ".".join([*above, *([each.module] if each.module else [])])
            # `from library.shared import dates` names a module too
            names |= {module, *(f"{module}.{alias.name}" for alias in each.names)}
    paths = {f"{name.replace('.', '/')}.py" for name in names if name.split(".")[0] == "library"}
    return frozenset(each for each in paths if is_module(each) or each in tree)


def texts_in(content: bytes) -> frozenset[str]:
    """The texts written out in its code, each as it is when it runs."""
    code = parsed(content)
    nodes = ast.walk(code) if code is not None else ()
    return frozenset(each.value for each in nodes if isinstance(each, ast.Constant) and isinstance(each.value, str))


def users_of(changed: Collection[str], tree: Tree) -> frozenset[str]:
    """What changed, and every file that depends on it, however far."""
    uses = {path: imported(path, tree) for path in tree if path.endswith(".py")}
    found = set(changed)
    while more := {path for path, needs in uses.items() if path not in found and needs & found}:
        found |= more
    return frozenset(found)


def tests_for(changed: Collection[str], tree: Tree) -> list[str]:
    """The tests to run: of what changed, and of all that uses it. Every one, once the project's settings changed."""
    if {PROJECT, LOCK} & set(changed) or any(not is_module(each) for each in changed):
        return sorted(filter(is_test, tree))
    touched = users_of(changed, tree)
    return sorted({each for path in touched for each in (path, test_of(path)) if is_test(each) and each in tree})
