"""The packages of the library, brought to their newest versions once they are a week old (D163), when any is newer."""

from jess.commands.library.installing import looked_up, vet
from jess.commands.library.published import PackageRefusedError, beyond_base, locked, required
from jess.commands.library.recorded import Library
from jess.library.bench import Bench
from jess.library.tree import LOCK, PROJECT


async def newer_packages(bench: Bench, library: Library) -> bytes | None:
    """The lock with them. None: none is newer, none is needed, or your own change to the project's settings waits."""
    tree = library.in_use
    if not beyond_base(required(tree)) or any(library.folder.get(each) != tree.get(each) for each in (PROJECT, LOCK)):
        return None
    try:
        lock = await looked_up(bench, tree, relock=True, newest=True)
    except PackageRefusedError:
        # The newest may not be used. Those in use still have to be safe, and this says when they aren't
        await vet(bench, tree)
        return None
    return lock if versions({**tree, LOCK: lock}) != versions(tree) else None


def versions(tree: dict[str, bytes]) -> str:
    return "\n".join(sorted(map(str, locked(tree))))
