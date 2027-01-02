"""
What is in a project's folder in Drive, by paths (tech §4.9).

Drive lets two files have one name, and a name hold what no path may: each file gets a path of its own here, the same
each time it is listed: its own, when a path may be that. Nothing is renamed there.
"""

import unicodedata
from collections.abc import Iterable
from pathlib import PurePosixPath

from jess.commands.project_files.paths import MAX_NAME_BYTES, MAX_PATH
from jess.providers.project_files import FileInFolder

# What a name that is too long is cut to, with room for what tells it from another
_CUT_BYTES = 200
# An extension longer than this is a part of the name
_KIND_BYTES = 20
_ID_SHOWN = 12
_NO_NAME = frozenset({"Cc", "Cs", "Zl", "Zp"})


class Listing:
    def __init__(self, files: Iterable[FileInFolder]) -> None:
        self.files: dict[str, FileInFolder] = {}
        # By the names they are under
        self.folders: dict[tuple[str, ...], str] = {}
        for each in sorted(files, key=lambda file: (file.within, file.name, file.external_id)):
            within = tuple(_named(part) for part in each.within)
            if each.is_folder:
                self.folders.setdefault((*within, _named(each.name)), each.external_id)
                continue
            path = "/".join((*within, _named(each.name)))
            self.files[self._free(path if len(path) <= MAX_PATH else _named(each.name), each.external_id)] = each

    def _free(self, path: str, file_id: str) -> str:
        """A second file of the same name is told from the first by its id."""
        if path not in self.files:
            return path
        pure = PurePosixPath(path)
        kind = pure.suffix if len(pure.suffix.encode()) <= _KIND_BYTES else ""
        stem = _cut(pure.name.removesuffix(kind), _CUT_BYTES - len(kind.encode()))
        told = f"{stem} ({file_id[:_ID_SHOWN]}){kind}"
        beside = str(pure.with_name(told))
        return beside if len(beside) <= MAX_PATH else told


def _named(given: str) -> str:
    """The name as a path may have it (`jess.commands.project_files.paths`)."""
    name = "".join("_" if each in "/\\" or unicodedata.category(each) in _NO_NAME else each for each in given)
    name = unicodedata.normalize("NFC", name).strip()
    if name in {"", ".", ".."} or name.casefold().startswith(".git"):
        name = f"_{name}"
    return name if len(name.encode()) <= MAX_NAME_BYTES else _cut(name, _CUT_BYTES)


def _cut(name: str, most: int) -> str:
    while len(name.encode()) > most:
        name = name[:-1].rstrip()
    return name
