"""
`backups/release.json`: which release writes the backups, for `jess restore` to pull the same one (tech §2.8, level 3).

It goes to the bucket with the backups. Written before a release starts, so before any change that release makes to the
database. Its address says where passkeys work: they are bound to it.
"""

import json
from pathlib import Path

from jess_host.install.actions import Action, File
from jess_host.install.layout import GROUP, ROOT, env_values
from jess_host.install.machine import Machine

NOTE = Path("backups") / "release.json"


def actions(machine: Machine, root: Path, version: str, now: str) -> list[Action]:
    """Nothing when it says so already. `since`: so a release gone back to is the newest again in the bucket."""
    said = {"version": version, "address": env_values(machine, root).get("JESS_ADDRESS", "")}
    try:
        there = json.loads(machine.read_text(root / NOTE) or "{}")
    except ValueError:
        there = {}
    if isinstance(there, dict) and {name: there.get(name) for name in said} == said:
        return []
    content = json.dumps({**said, "since": now}) + "\n"
    return [File(f"Write {root / NOTE}", root / NOTE, content.encode(), ROOT, GROUP, 0o640)]
