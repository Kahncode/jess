"""
List the tracked code files over 300 lines (AGENTS.md, Quality Gates).

`uv run scripts/file_lengths.py` prints each as `path: N lines (limit 300)` and exits 1; with none, it prints nothing
and exits 0. Generated files are left out by name, in GENERATED.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 300
PATTERNS = ("*.py", "*.ts", "*.tsx", "*.js", "*.css")
GENERATED = frozenset({"web/src/api/schema.ts"})


def too_long(root: Path) -> list[tuple[str, int]]:
    """The tracked code files over the limit, with their number of lines."""
    listed = subprocess.run(["git", "ls-files", "-z", "--", *PATTERNS], cwd=root, check=True, capture_output=True)  # noqa: S603, S607
    found = []
    for name in listed.stdout.decode().split("\0"):
        path = root / name
        # A file deleted but not yet staged is still listed
        if not name or name in GENERATED or not path.is_file():
            continue
        lines = len(path.read_bytes().splitlines())
        if lines > LIMIT:
            found.append((name, lines))
    return found


def main(root: Path = ROOT) -> int:
    found = too_long(root)
    for name, lines in found:
        print(f"{name}: {lines} lines (limit {LIMIT})")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
