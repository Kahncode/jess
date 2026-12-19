"""
Set up a clone for development (Windows, macOS, Linux): `uv run --no-project python scripts/setup.py`.

Needs uv on PATH, and pnpm for the web app (`corepack enable pnpm` installs the version `web/package.json` pins).
"""

import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = (
    ("uv", "sync", "--locked"),
    ("uv", "run", "pre-commit", "install", "--install-hooks"),
    ("pnpm", "--dir", "web", "install", "--frozen-lockfile"),
)
INSTALL = {
    "uv": "https://docs.astral.sh/uv/getting-started/installation/",
    "pnpm": "`corepack enable pnpm` (Node.js 22 or 24), or https://pnpm.io/installation",
}


def main() -> int:
    for step in STEPS:
        tool = shutil.which(step[0])
        if tool is None:
            print(f"error: {step[0]} is not on PATH, install it with {INSTALL[step[0]]}", file=sys.stderr)
            return 1
        print(f"$ {shlex.join(step)}", flush=True)
        code = subprocess.run([tool, *step[1:]], cwd=ROOT, check=False).returncode  # noqa: S603
        if code != 0:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
