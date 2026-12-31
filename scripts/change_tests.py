"""
Run the tests a change needs: fact's `test` check (`.fact/repo.yaml`). CI alone runs the full suite.

`uv run scripts/change_tests.py` runs the test files the branch adds or edits since it left `origin/main`, committed or
not, and WHOLE_APP_TESTS, those a change anywhere can break. It does not guess which others a change could break: whoever
wrote it ran those, and CI runs them all before a merge. A change to documents alone runs nothing. Arguments go to pytest.
"""

import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "origin/main"
# Every one runs at each change: keep the list short and its tests fast
WHOLE_APP_TESTS = (
    "tests/test_agent_reach.py",
    "tests/test_commands.py",
    "tests/test_migrations.py",
    "tests/test_one_word.py",
    "tests/test_user_data.py",
)


def git(root: Path, *args: str) -> list[str]:
    """The paths a git command lists, separated by NUL."""
    done = subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)  # noqa: S603, S607
    return [name for name in done.stdout.decode().split("\0") if name]


def changed_files(root: Path, base: str = BASE) -> set[str]:
    """What the branch changes since it left the base, committed or not; a renamed file under both names."""
    return {
        *git(root, "diff", "--name-only", "--no-renames", "-z", "--merge-base", base),
        *git(root, "ls-files", "--others", "--exclude-standard", "-z"),
    }


def is_test(name: str) -> bool:
    return name.startswith(("tests/", "host/tests/")) and Path(name).match("test_*.py")


def files_to_run(root: Path, changed: Iterable[str]) -> list[str]:
    """The test files to run, each once; one the change deletes is left out."""
    code = [name for name in changed if not name.startswith("docs/") and name not in {"AGENTS.md", "README.md"}]
    if not code:
        return []
    return sorted({*WHOLE_APP_TESTS, *(name for name in code if is_test(name) and (root / name).is_file())})


def main(arguments: list[str]) -> int:
    tests = files_to_run(ROOT, changed_files(ROOT))
    if not tests:
        print("No test to run: the change is only documents")
        return 0
    return subprocess.run([sys.executable, "-m", "pytest", *arguments, *tests], cwd=ROOT, check=False).returncode  # noqa: S603


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
