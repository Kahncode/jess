"""
The files of your projects kept in Drive, as `jess` and the `secrets` container say it to each other (tech §4.9, D221).

Each is a write that touches only you and loses nothing, so no effect: a folder or a file made, a new version of one,
another name, the trash and back. `secrets` makes it only in a project's folder, and never where others see it.
"""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Base64Bytes, Field, StringConstraints, model_validator

from shared.drive_contract import FileId
from shared.secrets_contract import Data

# What one file may hold: the broker gives no more back
MOST_KEPT_BYTES = 10 * 1024 * 1024
# The most versions of one file that Google keeps for good
MOST_KEPT_VERSIONS = 200
# What `secrets` answers itself, beside what Google does: others see the file or its place, so it takes your yes,
OTHERS_SEE = 423
# and the file has as many versions kept for good as Google allows
VERSIONS_FULL = 507

RevisionId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,190}$")]
FileName = Annotated[str, StringConstraints(min_length=1, max_length=240)]


def document_version(modified: str) -> str:
    """The version of one of Google's own documents, which have no revision to name: when it was last changed."""
    return "at" + "".join(each for each in modified if each.isdigit())


class KeepAction(StrEnum):
    FOLDER = "folder"
    ADD = "add"
    SAVE = "save"
    RENAME = "rename"
    # To the trash, where it stays 30 days
    REMOVE = "remove"
    # Out of it
    PUT_BACK = "put_back"


_NEEDS: dict[KeepAction, tuple[frozenset[str], frozenset[str]]] = {
    # What each needs, and what it may have beside
    KeepAction.FOLDER: (frozenset({"name"}), frozenset({"folder", "key"})),
    KeepAction.ADD: (frozenset({"name", "folder", "content"}), frozenset()),
    KeepAction.SAVE: (frozenset({"file", "was", "content"}), frozenset()),
    KeepAction.RENAME: (frozenset({"file", "was", "name", "folder"}), frozenset()),
    KeepAction.REMOVE: (frozenset({"file", "was"}), frozenset()),
    KeepAction.PUT_BACK: (frozenset({"file"}), frozenset()),
}


class KeepFile(Data):
    """One of these writes. `was`: the version it is of, and it is refused when the file has another by now."""

    action: KeepAction
    file: FileId | None = None
    was: RevisionId | None = None
    # Where it goes. None for a folder: the top of your Drive
    folder: FileId | None = None
    name: FileName | None = None
    # Of a folder Jess makes once: one that has it already is the one that is given
    key: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,40}$")] | None = None
    content: Annotated[Base64Bytes | None, Field(repr=False)] = None

    @model_validator(mode="after")
    def _whole(self) -> Self:
        needs, may = _NEEDS[self.action]
        given = {name for name, value in self if value is not None} - {"action"}
        if not needs <= given <= needs | may:
            msg = f"{self.action} needs {', '.join(sorted(needs))}"
            raise ValueError(msg)
        return self
