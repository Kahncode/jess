"""The restore tests Jess hasn't heard of yet, in `updates/restore-test.json`, which is root's alone."""

import json
from pathlib import Path

from jess_host.update.state import EVENTS_KEPT, write_file

STATE_FILE = "restore-test.json"
FORMAT = 1
type Result = dict[str, str | None]


class Store:
    def __init__(self, folder: Path) -> None:
        self.path = folder / STATE_FILE

    def load(self) -> list[Result]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        if data.get("format") != FORMAT:
            msg = f"The restore tests' state has format {data.get('format')!r}, not {FORMAT}"
            raise ValueError(msg)
        return data["unreported"]

    def save(self, unreported: list[Result]) -> None:
        # Bounded, as the updater's: before Jess has a user, none is taken
        content = {"format": FORMAT, "unreported": unreported[-EVENTS_KEPT:]}
        write_file(self.path, json.dumps(content, indent=2) + "\n", 0o600, None)

    def add(self, result: Result) -> None:
        self.save([*self.load(), result])
