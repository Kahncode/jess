"""
What a fix of a script that broke may be (D171), read from its code: it stays within the script, and widens nothing.

Every test there was is kept as it is, with at least one more. No script gets a tool, a host or a key it didn't have,
also by a shared module it stands on.
"""

import ast
from collections.abc import Iterator, Mapping

from jess.library.graph import parsed
from jess.library.needing import ANYWHERE, BadNeedsError, Needs, all_needs, stands_on
from jess.library.tree import Tree, is_module, is_script, is_test, script_name, script_path, test_of


def may_change(script: str, tree: Tree) -> frozenset[str]:
    """The script, the shared modules it stands on, and the tests of each."""
    modules = {path for path in stands_on(script_path(script), tree) if is_module(path) and not is_test(path)}
    return frozenset(modules | {test_of(path) for path in modules})


def widened(before: Tree, after: Tree) -> list[str]:
    """What a script would reach that it didn't: "total: the host api.example.com"."""
    return [
        f"{script_name(path)}: the {kind} {name}"
        for path in sorted(filter(is_script, after))
        for kind, name in _more(all_needs(path, before) if path in before else Needs(), all_needs(path, after))
    ]


def _more(had: Needs, has: Needs) -> Iterator[tuple[str, str]]:
    yield from (("tool", each) for each in has.tools if each not in had.tools)
    if ANYWHERE not in had.hosts:
        yield from (("host", each) for each in has.hosts if each not in had.hosts)
    yield from (("key", each) for each in has.keys if each not in had.keys)


def wrong_fix(script: str, files: Mapping[str, bytes], before: Tree) -> Iterator[str]:
    """Why these files are no fix of the script. Nothing: they may be one."""
    if beyond := sorted(files.keys() - may_change(script, before)):
        yield f"change only the script, what it stands on, and their tests: not {', '.join(beyond)}"
        return
    if all(is_test(path) or before.get(path) == content for path, content in files.items()):
        yield "the code is as it was: mend it"
    tests = [(before.get(path, b""), content) for path, content in files.items() if is_test(path)]
    kept = [(_tests(was), _tests(now)) for was, now in tests]
    if gone := sorted({name for was, now in kept for name, code in was.items() if now.get(name) != code}):
        yield f"keep these tests as they are: {', '.join(gone)}"
    if not any(now.keys() - was.keys() for was, now in kept):
        yield "add a test, with a name of its own, that breaks the script as it was in the same way"
    try:
        if more := widened(before, {**before, **files}):
            yield f"a fix gives a script nothing more to reach: {', '.join(more)}"
    except BadNeedsError as error:
        yield str(error)


def adds_a_test(before: Tree, after: Tree) -> bool:
    """Of something there was: a test that wasn't there, or says something else."""
    return any(
        _tests(before[path]).get(name) != code
        for path, content in after.items()
        if is_test(path) and path in before and before[path] != content
        for name, code in _tests(content).items()
    )


def _tests(content: bytes) -> dict[str, str]:
    """Each test by its name, in its class if it is in one, with its code."""
    code = parsed(content)
    return dict(_within(code, "")) if code is not None else {}


def _within(node: ast.Module | ast.ClassDef, name: str) -> Iterator[tuple[str, str]]:
    for each in node.body:
        if isinstance(each, ast.ClassDef):
            yield from _within(each, f"{name}{each.name}.")
        elif isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef) and each.name.startswith("test"):
            yield f"{name}{each.name}", ast.dump(each)
