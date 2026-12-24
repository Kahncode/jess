"""A tracked code file over the limit fails the check, unless it is generated."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from file_lengths import main


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "a répo"
    root.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)  # noqa: S607
    return root


def write(root: Path, name: str, lines: int, *, tracked: bool = True) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x\n" * lines)
    if tracked:
        subprocess.run(["git", "add", "--", name], cwd=root, check=True)  # noqa: S607


def test_lists_each_tracked_code_file_over_the_limit(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "app/é.py", 301)
    write(repo, "web/page.tsx", 450)
    write(repo, "app/full.py", 300)
    assert main(repo) == 1
    assert sorted(capsys.readouterr().out.splitlines()) == [
        "app/é.py: 301 lines (limit 300)",
        "web/page.tsx: 450 lines (limit 300)",
    ]


def test_passes_silently_on_what_it_leaves_out(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "web/src/api/schema.ts", 301)
    write(repo, "docs/long.md", 301)
    write(repo, "untracked.py", 301, tracked=False)
    write(repo, "deleted.py", 301)
    (repo / "deleted.py").unlink()
    assert main(repo) == 0
    assert capsys.readouterr().out == ""
