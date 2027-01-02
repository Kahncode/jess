"""What a file of a project may be called: a path inside the project's folder, and nowhere else."""

import unicodedata

from jess.commands.project_files.places import BadPathError

MAX_PATH = 500
# What a file system takes for one name, in bytes, with room left
_MAX_NAME_BYTES = 240


def checked_path(given: str) -> str:
    """The path as it is kept. Refused when it would leave the folder, or is git's own."""
    path = unicodedata.normalize("NFC", given)
    if not 0 < len(path) <= MAX_PATH:
        raise BadPathError(f"it takes 1 to {MAX_PATH} characters")  # noqa: EM102, TRY003
    if "\\" in path or any(unicodedata.category(each) in {"Cc", "Cs", "Zl", "Zp"} for each in path):
        raise BadPathError("it has a character that no name may have")  # noqa: EM101, TRY003
    for name in path.split("/"):
        if name in {"", ".", ".."}:
            raise BadPathError("it must stay inside the project's folder")  # noqa: EM101, TRY003
        if name != name.strip() or len(name.encode()) > _MAX_NAME_BYTES:
            raise BadPathError("a name in it is too long, or starts or ends with a space")  # noqa: EM101, TRY003
        if name.casefold().startswith(".git"):
            raise BadPathError("git keeps the names that start with .git for itself")  # noqa: EM101, TRY003
    return path
