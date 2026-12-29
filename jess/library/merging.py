"""A change made on an older version of a file, put on the one there is now (tech §4.6). Blocking."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

# What `git merge-file` answers above the number of conflicts, 127 at most
_FAILED = 128


def merged(base: bytes, ours: bytes, theirs: bytes, *, ours_first: bool = False) -> bytes | None:
    """
    `ours` with what changed from `base` to `theirs`. None: both changed the same lines.

    `ours_first`: where they did, ours stay, and there is always an answer.
    """
    with TemporaryDirectory(prefix="jess-merge-") as folder:
        names = ("ours", "base", "theirs")
        for name, content in zip(names, (ours, base, theirs), strict=True):
            Path(folder, name).write_bytes(content)
        environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        done = subprocess.run(  # noqa: S603 - git, on files of our own naming and no shell
            ["git", "merge-file", "--stdout", "--quiet", *(["--ours"] if ours_first else []), *names],  # noqa: S607
            cwd=folder,
            env=environment | {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
            capture_output=True,
            check=False,
        )
    if done.returncode < 0 or done.returncode >= _FAILED:
        msg = f"git merge-file failed: {done.stderr.decode('utf-8', 'replace').strip()}"
        raise OSError(msg)
    return done.stdout if done.returncode == 0 else None
