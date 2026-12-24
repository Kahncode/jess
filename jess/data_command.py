"""
`python -m jess data …`: the data repository while Jess is stopped, for the host tools (tech §2.8).

- `save`: commit what no commit holds yet, and print the commit: where undoing returns to.
- `go-back TIME`: every file as it was then. `return-to COMMIT`: every file as that commit has it.
- `restore BUNDLE`: the whole history, on a new server.
"""

from datetime import datetime
from pathlib import Path
from typing import TextIO

from jess.data_repo import DataRepo, DataRepoError
from jess.settings import JessSettings


def main(settings: JessSettings, action: str, given: str | None, out: TextIO, err: TextIO) -> int:
    if settings.data.root is None:
        err.write("No data folder is set: data.root\n")
        return 1
    try:
        repo = DataRepo(settings.data.root)
        if action == "save":
            out.write(f"{repo.save()}\n")
        elif action == "go-back":
            repo.go_back(datetime.fromisoformat(given or ""))
        elif action == "return-to":
            repo.return_to(given or "")
        else:
            repo.restore(Path(given or ""))
    except (DataRepoError, OSError, ValueError) as error:
        err.write(f"{error}\n")
        return 1
    return 0
