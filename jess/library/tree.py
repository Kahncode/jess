"""The library's files, by their paths in `skills/`: which there may be, and the name of all of them together."""

import hashlib
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

# A whole version of the library: what each file holds
type Tree = Mapping[str, bytes]

PROJECT, LOCK = "pyproject.toml", "uv.lock"
SHARED, SCRIPTS = "library/shared/", "library/scripts/"
# Jess's own: a script is written beside them, and none changes them
_OWN = frozenset(
    {
        PROJECT,
        LOCK,
        "library/__init__.py",
        "library/needs.py",
        "library/shared/__init__.py",
        "library/scripts/__init__.py",
    }
)
_TEST = "_test.py"
_MODULE = re.compile(r"library/(shared|scripts)/[a-z][a-z0-9_]{0,59}\.py")
_SEED = Path(__file__).parent / "seed"


def is_module(path: str) -> bool:
    """A script, a shared module, or the tests beside one: what may be written."""
    return _MODULE.fullmatch(path) is not None


def is_library_file(path: str) -> bool:
    return path in _OWN or is_module(path)


def is_test(path: str) -> bool:
    return is_module(path) and path.endswith(_TEST)


def is_script(path: str) -> bool:
    return is_module(path) and path.startswith(SCRIPTS) and not is_test(path)


def test_of(path: str) -> str:
    """Where a module's tests are: beside it."""
    return f"{path.removesuffix('.py')}{_TEST}"


def module_of(path: str) -> str:
    """The module a file is the tests of, or the file itself."""
    return f"{path.removesuffix(_TEST)}.py" if is_test(path) else path


def script_path(name: str) -> str:
    return f"{SCRIPTS}{name}.py"


def script_name(path: str) -> str:
    return path.removeprefix(SCRIPTS).removesuffix(".py")


def units(paths: Iterable[str]) -> list[list[str]]:
    """What is checked by itself: a module with its tests, and the project's settings."""
    named: dict[str, list[str]] = {}
    for path in paths:
        name = (
            PROJECT if path in {PROJECT, LOCK} else path if is_test(path) or not path.endswith(".py") else test_of(path)
        )
        named.setdefault(name, []).append(path)
    return list(named.values())


def digest_of(tree: Tree) -> str:
    """The same for the same files, whatever their order."""
    whole = hashlib.sha256()
    for path in sorted(tree):
        for part in (path.encode(), tree[path]):
            whole.update(len(part).to_bytes(8, "big"))
            whole.update(part)
    return whole.hexdigest()


def seed() -> dict[str, bytes]:
    """What a new instance starts with."""
    found = {each.relative_to(_SEED).as_posix(): each for each in _SEED.rglob("*") if each.is_file()}
    return {path: at.read_bytes() for path, at in sorted(found.items()) if is_library_file(path)}
