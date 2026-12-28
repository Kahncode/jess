"""
The memory a run holds, all its processes together, as the container's `/proc` tells.

What no process maps isn't there. The seccomp profile refuses the calls made to hold such memory. What remains, in sockets,
in pipes and in shared memory let go of, is held by the container's limit alone (D175, docs/as-built/sandbox.md).
"""

from collections.abc import Iterator
from pathlib import Path

# Not the pages of programs and libraries, which runs share: RssFile
_COUNTED = ("RssAnon:", "RssShmem:", "VmSwap:")


def memory_mb(root: int, proc: Path = Path("/proc")) -> float:
    """
    Of the process `root` and all that descend from it.

    A run's orphans stay its first process's, so none gets away. Memory that processes share is counted for each:
    over, never under.
    """
    parents: dict[int, int] = {}
    held: dict[int, int] = {}
    for process in _processes(proc):
        try:
            status = (process / "status").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue  # it ended meanwhile
        said = dict(line.split(":", 1) for line in status.splitlines() if ":" in line)
        number = int(process.name)
        parents[number] = int(said.get("PPid", "0"))
        held[number] = sum(int(said.get(name[:-1], "0").split()[0]) for name in _COUNTED)
    return sum(kilobytes for number, kilobytes in held.items() if _descends(number, root, parents)) / 1024


def _processes(proc: Path) -> Iterator[Path]:
    return (each for each in proc.iterdir() if each.name.isdigit())


def _descends(number: int, root: int, parents: dict[int, int]) -> bool:
    seen: set[int] = set()
    while number != root:
        if number in seen or number not in parents:
            return False
        seen.add(number)
        number = parents[number]
    return True
