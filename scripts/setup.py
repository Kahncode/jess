"""Set up a clone for development (Windows, macOS, Linux): `python scripts/setup.py`. Needs only uv on PATH."""

import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = (
    ("uv", "sync", "--locked"),
    ("uv", "run", "pre-commit", "install", "--install-hooks"),
)


def main() -> int:
    uv = shutil.which("uv")
    if uv is None:
        print("error: uv is not on PATH, see https://docs.astral.sh/uv/getting-started/installation/", file=sys.stderr)
        return 1
    for step in STEPS:
        print(f"$ {shlex.join(step)}", flush=True)
        code = subprocess.run([uv, *step[1:]], cwd=ROOT, check=False).returncode  # noqa: S603
        if code != 0:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
