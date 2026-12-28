"""
The locked packages, downloaded and put in `packages/`, each only when its hash is the one the lock has.

In a sandbox run of its own, which holds the project's two files alone. Wheels only: no code of a package runs.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_LISTED = "requirements.txt"
_OURS = {
    "UV_NO_CONFIG": "1",
    "UV_NO_PROGRESS": "1",
    "UV_PYTHON_DOWNLOADS": "never",
    # As many threads as a run has room for, whatever the machine has
    "UV_CONCURRENT_DOWNLOADS": "8",
    "UV_CONCURRENT_INSTALLS": "4",
    "RAYON_NUM_THREADS": "4",
    "TOKIO_WORKER_THREADS": "4",
}


def _uv(cache: str, *command: str) -> None:
    environment = os.environ | _OURS | {"UV_CACHE_DIR": cache}
    done = subprocess.run(
        ["uv", *command, "--python", sys.executable, "--no-build"],  # noqa: S607
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        sys.exit(done.stderr)


def main(index: str) -> None:
    default = ("--default-index", f"{index}/simple")
    # Apart from what goes back
    with tempfile.TemporaryDirectory() as cache:
        _uv(cache, "export", "--frozen", "--no-dev", "--no-emit-project", "--output-file", _LISTED, *default)
        where = ("--target", "packages", "--link-mode", "copy")
        # The lock names every package there is to install: none is looked for beside it
        _uv(cache, "pip", "install", *where, "--require-hashes", "--no-deps", "--requirements", _LISTED, *default)
    # What a package would have you type, and uv's own lock
    shutil.rmtree("packages/bin", ignore_errors=True)
    Path("packages/.lock").unlink(missing_ok=True)


if __name__ == "__main__":
    main(sys.argv[1])
