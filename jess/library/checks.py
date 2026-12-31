"""
The checks of the library (tech §4.6), in the sandbox without network: format, lint and types, then the tests.

Two runs, as no code of the library runs in the first: nothing in it can speak for the format, the lint or the types.
The second runs the tests of what changed and of all that uses it, and reads what each script takes and gives.
"""

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ValidationError

from jess.library.described import misshapen
from jess.library.graph import tests_for
from jess.library.tree import Tree, is_library_file, is_script, script_name, script_path, test_of
from jess.sandbox.client import Ended, Limits, Program
from shared.sandbox_frames import Reason

if TYPE_CHECKING:
    # The commands use the checks, and it uses the commands
    from jess.library.bench import Bench

# In the sandbox's image, with the tools the checks run (jess_sandbox/Dockerfile)
PYTHON = "python3"
# Apart from the folder the program starts in, and from Python's own variables: only what it names is imported
_ISOLATED = ("-I", "-B", "-c")
LIMITS = Limits(seconds=300, memory_mb=1024, processes=200, files_mb=512)
_PROBLEM_LENGTH = 6_000
_RESULT = "result.json"


class Described(BaseModel):
    """What a script takes and gives, as JSON Schemas."""

    takes: dict[str, Any]
    gives: dict[str, Any]


class _Tested(BaseModel):
    problems: list[str]
    scripts: dict[str, Described]


@dataclass(frozen=True)
class Checked:
    # As the checks took them: formatted, when that was asked
    tree: Tree
    # Why it didn't pass. Empty: it did
    problems: tuple[str, ...] = ()
    # By their paths: the scripts whose tests ran
    scripts: Mapping[str, Described] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not self.problems


@cache
def program(name: str) -> str:
    """The code of one of `programs/`, which runs in the sandbox and never here."""
    return (Path(__file__).parent / "programs" / f"{name}.py").read_text(encoding="utf-8")


def command(name: str, *arguments: str) -> tuple[str, ...]:
    return (PYTHON, *_ISOLATED, program(name), *arguments)


async def check(
    bench: Bench, tree: Tree, changed: Collection[str], packages: Mapping[str, bytes], *, tidy: bool = False
) -> Checked:
    """
    `changed`: the paths that differ from a version that passed, those that went included. `packages`: those installed.

    `tidy`: format what changed first, and mend what the lint can by itself. For what Jess writes, never your own edits.
    """
    if problems := misshapen(tree):
        return Checked(tree, tuple(problems))
    # Named only then: a whole library may have more files than a program takes arguments
    to_tidy = sorted(path for path in changed if path in tree and path.endswith(".py")) if tidy else []
    looked = await bench.run(Program(command("look", *to_tidy), {**packages, **tree}, limits=LIMITS))
    if problem := _failed(looked):
        return Checked(tree, (problem,))
    if tidy:
        tree = {path: looked.files.get(path, content) for path, content in tree.items() if is_library_file(path)}
    return await run_tests(bench, tree, changed, packages)


async def run_tests(bench: Bench, tree: Tree, changed: Collection[str], packages: Mapping[str, bytes]) -> Checked:
    """The tests alone, of what changed and of all that uses it: passing them isn't passing the checks."""
    tests = tests_for(changed, tree)
    scripts = [script_name(path) for path in tree if is_script(path) and test_of(path) in tests]
    tested = await bench.run(
        Program(command("tests", json.dumps({"tests": tests, "scripts": scripts})), {**packages, **tree}, limits=LIMITS)
    )
    return _read(tree, tested)


def _failed(ended: Ended) -> str | None:
    if ended.reason is not Reason.FINISHED:
        return f"The checks met a limit: {ended.reason}"
    if ended.exit_code == 0:
        return None
    return _text(ended.out + ended.err) or f"The checks ended with the exit code {ended.exit_code}"


def _read(tree: Tree, ended: Ended) -> Checked:
    if problem := _failed(ended):
        return Checked(tree, (problem,))
    try:
        said = _Tested.model_validate_json(ended.files.get(_RESULT, b""))
    except ValidationError:
        return Checked(tree, ("The tests ended without a result",))
    scripts = {script_path(name): each for name, each in said.scripts.items()}
    return Checked(tree, tuple(each[:_PROBLEM_LENGTH] for each in said.problems), scripts)


def _text(printed: bytes) -> str:
    said = printed.decode("utf-8", "replace").replace("\0", "").strip()
    return said if len(said) <= _PROBLEM_LENGTH else f"{said[:_PROBLEM_LENGTH]}\n[more left out]"
