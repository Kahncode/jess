"""
Which paths are pages, and where links lead.

A page is a Markdown file in `brain/`, named by its path in it: `companies/Contoso.md`. Its folder says its kind, its
file's name is its own, which links use. A path is plain names one inside another: it can't leave `brain/`.
"""

import re
import unicodedata
from collections.abc import Iterable
from enum import StrEnum
from pathlib import PurePosixPath

from jess.commands.layer import CommandError

SUFFIX = ".md"
NAME_MAX_LENGTH = 100
_PATH_MAX_LENGTH = 500
# Not a name on every system, or what ends a link's name
_NOT_IN_NAMES = re.compile(r'[\\/:*?"<>|\[\]#^]')
_NEVER_IN_NAMES = re.compile(r'[\\/:*?"<>|\[\]#^\x00-\x1f\x7f-\x9f]+')


class PageKind(StrEnum):
    PERSON = "person"
    COMPANY = "company"
    PROJECT = "project"
    NOTE = "note"
    CORE = "core"


FOLDERS = {
    PageKind.PERSON: "people",
    PageKind.COMPANY: "companies",
    PageKind.PROJECT: "projects",
    PageKind.NOTE: "notes",
}
_KINDS = {folder: kind for kind, folder in FOLDERS.items()}
# The core facts page (features §16b), at the top of the brain
CORE_FACTS = f"Core facts{SUFFIX}"


class BadPathError(CommandError):
    status = 422
    code = "page_path"

    def __init__(self, path: str) -> None:
        super().__init__(f"This can't be a page of the brain: {path!r}")


def is_name(name: str) -> bool:
    """One plain name: never hidden, `..`, nor with a character that means something in a path or a link."""
    return (
        0 < len(name) <= NAME_MAX_LENGTH
        and not name.startswith((".", " "))
        and not name.endswith((".", " "))
        and not _NOT_IN_NAMES.search(name)
        and not any(unicodedata.category(character) in {"Cc", "Cs", "Zl", "Zp"} for character in name)
    )


def plain_name(said: str) -> str | None:
    """What someone called it, as a page's name: without what one can't hold. None: nothing is left."""
    name = " ".join(_NEVER_IN_NAMES.sub(" ", said).split())[:NAME_MAX_LENGTH].strip(" .'")
    return name if is_name(name) else None


def is_page(path: str) -> bool:
    return (
        path.endswith(SUFFIX)
        and len(path) <= _PATH_MAX_LENGTH
        and all(is_name(name) for name in path.removesuffix(SUFFIX).split("/"))
    )


def page_path(path: str) -> str:
    if not is_page(path):
        raise BadPathError(path)
    return path


def new_path(kind: PageKind, name: str) -> str:
    return page_path(f"{FOLDERS[kind]}/{name}{SUFFIX}")


def folder_of(path: str) -> str:
    return path.rpartition("/")[0]


def name_of(path: str) -> str:
    return PurePosixPath(path).name.removesuffix(SUFFIX)


def kind_of(path: str) -> PageKind:
    return PageKind.CORE if path == CORE_FACTS else _KINDS.get(path.partition("/")[0], PageKind.NOTE)


def same_name(name: str) -> str:
    """What two spellings of one name share."""
    return unicodedata.normalize("NFC", name).casefold()


def resolve(link: str, source: str, pages: Iterable[str]) -> str | None:
    """The page a link of `source` leads to, by its path or its name: of several, the one beside `source` first."""
    wanted = same_name(link.removesuffix(SUFFIX))
    found = [path for path in pages if wanted == same_name(path.removesuffix(SUFFIX) if "/" in link else name_of(path))]
    return min(found, key=lambda path: (folder_of(path) != folder_of(source), path), default=None)


def link_to(target: str, source: str, pages: Iterable[str]) -> str:
    """How `source` names the page in a link: its name, or its path when the name leads elsewhere."""
    name = name_of(target)
    return name if resolve(name, source, pages) == target else target.removesuffix(SUFFIX)
