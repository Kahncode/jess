"""
What is in a project's folder in Drive, by paths (tech §4.9).

Drive lets two files have one name, and a name hold what no path may: each file gets a path of its own here, the same
each time it is listed. Nothing is renamed there.
"""

import unicodedata
from collections.abc import Iterable
from pathlib import PurePosixPath

from jess.providers.project_files import FileInFolder

_MOST_BYTES = 200
_MOST_PATH = 480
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
            if len(path) > _MOST_PATH:
                path = _named(each.name)
            self.files[self._free(path, each.external_id)] = each

    def _free(self, path: str, file_id: str) -> str:
        """A second file of the same name is told from the first by its id."""
        if path not in self.files:
            return path
        pure = PurePosixPath(path)
        return str(pure.with_name(f"{pure.stem} ({file_id[:12]}){pure.suffix}"))


def _named(given: str) -> str:
    """The name as a path may have it (`jess.commands.project_files.paths`)."""
    name = "".join("_" if each in "/\\" or unicodedata.category(each) in _NO_NAME else each for each in given)
    name = unicodedata.normalize("NFC", name).strip()
    while len(name.encode()) > _MOST_BYTES:
        name = name[:-1].rstrip()
    return f"_{name}" if name in {"", ".", ".."} or name.casefold().startswith(".git") else name
