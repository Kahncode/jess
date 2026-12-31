"""A change runs the test files it adds or edits and those that check the whole app, and documents alone run none."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from change_tests import ROOT, WHOLE_APP_TESTS, changed_files, files_to_run


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", *args], cwd=root, check=True)  # noqa: S607


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "a répo"
    (root / "tests").mkdir(parents=True)
    for name in ("app.py", "tests/test_edited.py", "tests/test_deleted.py", "tests/test_left_alone.py"):
        (root / name).write_text("", encoding="utf-8")
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "add", ".")
    git(root, "commit", "--quiet", "--message=start")
    git(root, "switch", "--quiet", "--create=work")
    return root


def test_the_tests_a_branch_adds_or_edits_run_with_those_of_the_whole_app(repo: Path) -> None:
    (repo / "tests/test_edited.py").write_text("A = 1", encoding="utf-8")
    git(repo, "commit", "--quiet", "--all", "--message=change")
    (repo / "tests/test_deleted.py").unlink()
    (repo / "tests/test_été.py").write_text("", encoding="utf-8")

    changed = changed_files(repo, "main")

    assert changed == {"tests/test_edited.py", "tests/test_deleted.py", "tests/test_été.py"}
    assert files_to_run(repo, changed) == sorted([*WHOLE_APP_TESTS, "tests/test_edited.py", "tests/test_été.py"])


def test_documents_alone_run_none(repo: Path) -> None:
    assert files_to_run(repo, {"docs/guide.md", "AGENTS.md"}) == []


def test_those_of_the_whole_app_exist() -> None:
    assert [name for name in WHOLE_APP_TESTS if not (ROOT / name).is_file()] == []
