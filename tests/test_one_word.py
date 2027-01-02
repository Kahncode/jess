"""One word for what Jess does by itself (D165): the old one is left only in what is history."""

import subprocess
from pathlib import Path

_ROOT = Path(__file__).parents[1]
_OLD = "rit" + "ual"
# Old decisions are never rewritten, and research is what was said then
_HISTORY = ("docs/research/", "docs/spec/decisions.md", "docs/spec/decisions/")


def test_the_old_word_is_nowhere() -> None:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=_ROOT, check=True, capture_output=True)  # noqa: S607
    names = [each for each in listed.stdout.decode().split("\0") if each and not each.startswith(_HISTORY)]
    files = [(name, _ROOT / name) for name in names if (_ROOT / name).is_file()]
    found = [name for name, path in files if _OLD in name.lower() or _OLD.encode() in path.read_bytes().lower()]
    assert found == []
