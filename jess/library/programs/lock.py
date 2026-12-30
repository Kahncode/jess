"""
The packages the library needs, chosen from the index and locked with their hashes, and what the index says of each.

In a sandbox run of its own, which holds the project's two files alone. Wheels only: no code of a package runs. Leaves
`report.json`. Exits 1 with why when there is no choice to make.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_PINNED = re.compile(r"^([A-Za-z0-9._-]+)==([A-Za-z0-9.!+_-]+)", re.MULTILINE)
_AT_ONCE = 8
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


def _uv(cache: str, index: str, *command: str) -> str:
    environment = os.environ | _OURS | {"UV_CACHE_DIR": cache}
    everywhere = ["--default-index", f"{index}/simple", "--python", sys.executable, "--no-build"]
    done = subprocess.run(
        ["uv", *command, *everywhere],  # noqa: S607
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0:
        sys.exit(done.stderr)
    return done.stdout


def _about(index: str, name: str, version: str) -> dict[str, object] | None:
    """None: the index doesn't know it."""
    try:
        with urllib.request.urlopen(f"{index}/pypi/{name}/{version}/json", timeout=60) as answer:  # noqa: S310
            said = json.load(answer)
    except urllib.error.HTTPError as error:
        if error.code == 404:  # noqa: PLR2004
            return None
        raise
    return {
        "name": name,
        "version": version,
        "files": [
            {"sha256": each["digests"]["sha256"], "uploaded": each["upload_time_iso_8601"]} for each in said["urls"]
        ],
        "vulnerabilities": [
            {"id": each["id"], "fixed_in": each.get("fixed_in") or []}
            for each in said["vulnerabilities"]
            if not each.get("withdrawn")
        ],
    }


def main(index: str, before: str, newer: str = "") -> None:
    """
    `before`: only what was published by then. Empty: the versions stay as they are locked.

    `newer`: anything, to leave the versions locked before for the newest there are.
    """
    # Apart from what goes back
    with tempfile.TemporaryDirectory() as cache:
        if before:
            _uv(cache, index, "lock", "--exclude-newer", before, *(["--upgrade"] if newer else []))
        listed = _uv(cache, index, "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes", "--no-header")
    with ThreadPoolExecutor(_AT_ONCE) as several:
        found = several.map(lambda each: _about(index, *each), _PINNED.findall(listed))
    Path("report.json").write_text(json.dumps([each for each in found if each]), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
