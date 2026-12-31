"""The checks of the script library (tech §4.6), with the real tools, in the sandbox's service."""

import sys
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from jess.commands.library.installing import installed
from jess.library import checks
from jess.library import tree as files
from jess.library.bench import Bench
from jess.library.checks import Checked, check
from jess.sandbox import running
from jess_sandbox import asked
from tests.sandbox_desk import running_sandbox

HELPER, SCRIPT = "library/shared/doubling.py", files.script_path("twice")
_FILES = {
    HELPER: '''"""Doubles a number."""


def double(number: int) -> int:
    return 2 * number
''',
    files.test_of(HELPER): """from library.shared.doubling import double


def test_doubles() -> None:
    assert double(0) == 0
""",
    SCRIPT: '''"""Gives twice a number."""

from pydantic import BaseModel

from library.shared.doubling import double


class Given(BaseModel):
    number: int


class Answer(BaseModel):
    twice: int


def run(given: Given) -> Answer:
    return Answer(twice=double(given.number))
''',
    files.test_of(SCRIPT): """from library.scripts.twice import Given, run


class TestTwice:
    def test_gives_twice(self) -> None:
        assert run(Given(number=3)).twice == 6
""",
}
TREE = files.seed() | {path: text.encode() for path, text in _FILES.items()}


@pytest.fixture
async def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Bench]:
    monkeypatch.setattr(checks, "PYTHON", sys.executable)
    # Without a user namespace of its own, a run's limit counts all that this machine's user runs, the other tests included
    monkeypatch.setattr(asked, "MOST", replace(asked.MOST, processes=5000))
    monkeypatch.setattr(checks, "LIMITS", replace(checks.LIMITS, processes=5000))
    async with running_sandbox(tmp_path) as sandbox:
        monkeypatch.setattr(running, "get_settings", lambda: SimpleNamespace(sandbox=sandbox.settings))
        # The checks reach the sandbox alone
        yield Bench(cast("Any", None), cast("Any", None))


async def _changed(bench: Bench, path: str, old: str, new: str, *, tidy: bool = False) -> Checked:
    text = TREE[path].decode()
    assert old in text
    return await check(bench, TREE | {path: text.replace(old, new).encode()}, {path}, {}, tidy=tidy)


async def test_what_a_new_instance_starts_with_passes_and_a_script_says_what_it_takes_and_gives(bench: Bench) -> None:
    checked = await check(bench, TREE, set(TREE), {})
    assert checked.problems == ()
    assert checked.tree == TREE
    assert checked.scripts.keys() == {SCRIPT, files.script_path("export_prompt")}
    twice = checked.scripts[SCRIPT]
    assert twice.takes["properties"]["number"]["type"] == "integer"
    assert twice.gives["required"] == ["twice"]


@pytest.mark.parametrize(
    ("path", "old", "new", "said"),
    [
        pytest.param(files.test_of(SCRIPT), "== 6", "== 7", "test_gives_twice", id="a test fails"),
        pytest.param(SCRIPT, "double(given.number)", "str(given.number)", "reportArgumentType", id="types"),
        pytest.param(SCRIPT, "from pydantic", "import os\n\nfrom pydantic", "F401", id="lint"),
        pytest.param(SCRIPT, "number: int", "number:  int", "+    number: int", id="format"),
        pytest.param(
            files.test_of(HELPER),
            "    assert",
            '    import pytest  # noqa: PLC0415\n\n    pytest.skip("later")\n    assert',
            "doesn't run",
            id="a test that is skipped",
        ),
        # The helper's own test passes, and so do the types: the test of the script that uses it says it broke
        pytest.param(HELPER, "2 * number", "number * number", "test_gives_twice", id="what uses it breaks"),
    ],
)
async def test_a_change_that_fails_a_check_does_not_pass(
    bench: Bench, path: str, old: str, new: str, said: str
) -> None:
    checked = await _changed(bench, path, old, new)
    assert not checked.passed
    assert said in checked.problems[0]


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({files.test_of(SCRIPT): None}, "has no tests"),
        ({SCRIPT: "def run(:"}, "isn't valid Python"),
        ({HELPER: None, files.test_of(HELPER): None}, "imports library/shared/doubling.py, which isn't there"),
        ({SCRIPT: '"""Says."""\n\nNEEDS = Needs(tools=("code_run",))\n'}, "no script can have the tool code_run"),
        ({SCRIPT: '"""Says."""\n\nNEEDS = Needs(packages=tuple(found))\n'}, "written out"),
        (
            {SCRIPT: '"""Says."""\n\nfrom library.scripts import other\n', files.script_path("other"): '"""Is."""'},
            "other",
        ),
    ],
)
async def test_a_library_out_of_shape_is_refused_before_anything_runs(
    changes: dict[str, str | None], said: str
) -> None:
    tree = TREE | {path: text.encode() for path, text in changes.items() if text is not None}
    tree = {path: content for path, content in tree.items() if changes.get(path, "") is not None}
    # No sandbox is there: it would fail
    checked = await check(Bench(cast("Any", None), cast("Any", None)), tree, set(changes), {})
    assert said in "\n".join(checked.problems)


async def test_what_jess_writes_is_formatted_first_and_kept_so(bench: Bench) -> None:
    checked = await _changed(bench, SCRIPT, "number: int\n", "number:int\n\n\n\n\n", tidy=True)
    assert checked.problems == ()
    assert checked.tree == TREE


async def test_a_library_of_many_modules_is_checked_whole(bench: Bench) -> None:
    # More files than a program takes arguments
    many = {files.SHARED + f"part_{number}": f"N = {number}\n" for number in range(130)}
    modules = {f"{name}.py": f'"""One of many."""\n\n{code}'.encode() for name, code in many.items()}
    test = b"def test_is_there() -> None:\n    assert True\n"
    tree = TREE | modules | {files.test_of(path): test for path in modules}
    assert (await check(bench, tree, set(tree), {})).problems == ()


async def test_jess_s_functions_go_only_beside_a_library_that_uses_them() -> None:
    # Reading their types would hold every check up
    nowhere = Bench(cast("Any", None), cast("Any", None))
    assert await installed(nowhere, TREE) == {}
    assert [*await installed(nowhere, TREE | {SCRIPT: b"import library.jess"})] == ["library/jess.py"]
