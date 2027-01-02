"""
`python -m jess data …`: the data repository while Jess is stopped, for the host tools (tech §2.8).

- `save`: commit what no commit holds yet, and print the commit: where undoing returns to.
- `go-back TIME`: every file as it was then. `return-to COMMIT`: every file as that commit has it.
- `restore BUNDLE [OBJECTS]`: the whole history, on a new server, with the objects of git LFS in that folder.
- `objects BUNDLE`: the SHA-256 of each object of git LFS a bundle points at, one a line, for the restore test.
"""

import tempfile
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import TextIO

from jess.data_lfs import objects_in_bundle
from jess.data_repo import DataRepo, DataRepoError
from jess.settings import JessSettings


def main(settings: JessSettings, action: str, given: Sequence[str], out: TextIO, err: TextIO) -> int:
    about = given[0] if given else ""
    if settings.data.root is None:
        err.write("No data folder is set: data.root\n")
        return 1
    try:
        repo = DataRepo(settings.data.root)
        if action == "save":
            out.write(f"{repo.save()}\n")
        elif action == "go-back":
            repo.go_back(datetime.fromisoformat(about))
        elif action == "return-to":
            repo.return_to(about)
        elif action == "objects":
            with tempfile.TemporaryDirectory(dir=Path(about).parent) as work:
                out.writelines(f"{sha256}\n" for sha256 in sorted(objects_in_bundle(Path(about), Path(work))))
        else:
            repo.restore(Path(about), Path(given[1]) if given[1:] else None)
    except (DataRepoError, OSError, ValueError) as error:
        err.write(f"{error}\n")
        return 1
    return 0
