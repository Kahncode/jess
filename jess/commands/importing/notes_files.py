"""What a piece of a part of notes is, told by code (features §4b): a note, a file beside notes, or a page of the web."""

import json
import re
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from jess.commands.brain.page import Page
from jess.commands.brain.paths import plain_name
from jess.db.import_models import ImportPiece

# What people write notes in. Anything else is a file: kept as it is, never words of a page
_WRITTEN_IN = frozenset(
    {
        "text/plain",
        "text/csv",
        "application/json",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
)
_DRAWN = frozenset({".svg", ".canvas", ".excalidraw"})
_TITLES = ("title", "name", "subject")
# How the apps that keep a page of the web say where it is from, at its top
_FROM = r"(?:source|url|link|href|permalink|canonical|original|origin|via|clipped|quelle|fuente|fonte|origine|bron)"
_ADDRESS = r"[\s\W]*(https?://[^\s\"'<>()\[\]]+)"
_NAMED = re.compile(rf"^\W*(?:[\w-]+[ _-])?{_FROM}(?:[ _-][\w-]+)?\W*:{_ADDRESS}", re.IGNORECASE | re.MULTILINE)
_ALONE = re.compile(r"^\W*(https?://[^\s\"'<>()\[\]]+)\W*$", re.MULTILINE)
_LINKED = re.compile(r"^\W*\[[^\[\]\n]*\]\((https?://[^\s()]+)\)\W*$", re.MULTILINE)
_CLIPPED = re.compile(
    r"^\W*(?:tags?|type|category)?\W*:?.*\b(?:web ?)?clipp(?:ings?|ed)\b", re.IGNORECASE | re.MULTILINE
)
_TOP = 6
_A_WEB_PAGE = "a web page"


def is_file(piece: ImportPiece) -> bool:
    if piece.row_number is not None:
        return False
    drawn = PurePosixPath(piece.path).suffix.casefold() in _DRAWN
    return drawn or not piece.readable or piece.media_type not in _WRITTEN_IN


def note_text(piece: ImportPiece, text: str) -> str:
    """A row of a table as lines, `name: value`: the words of each field as they are."""
    if piece.row_number is None:
        return text
    fields: dict[str, Any] = json.loads(text)
    said = [(name, _value(each)) for name, each in fields.items()]
    return "".join(f"{name}:\n{each}\n" if "\n" in each else f"{name}: {each}\n" for name, each in said if each)


def _value(value: Any) -> str:  # noqa: ANN401 - any JSON
    if value is None or isinstance(value, str):
        return value or ""
    return json.dumps(value, ensure_ascii=False)


def note_name(piece: ImportPiece, text: str) -> str:
    """What it is called there."""
    stem = PurePosixPath(piece.path).stem
    if piece.row_number is None:
        return plain_name(stem) or "Note"
    fields = {name.casefold(): each for name, each in json.loads(text).items() if isinstance(each, str)}
    title = next((fields[name] for name in _TITLES if fields.get(name)), "")
    return plain_name(title) or plain_name(f"{stem} {piece.row_number}") or "Note"


def clipped_from(text: str) -> str | None:
    """
    Whose page of the web it is, when it says at its top where it was taken from. None: it doesn't.

    When in doubt it is one: a note of yours that starts with an address is then a claim, which you can confirm.
    """
    page = Page.of(text)
    front = "".join(page.lines[: page.body])
    first = "".join([line for line in page.lines[page.body :] if line.strip()][:_TOP])
    found = _NAMED.search(front) or _NAMED.search(first) or _ALONE.search(first) or _LINKED.search(first)
    if found is not None:
        return urlsplit(found[1]).hostname or _A_WEB_PAGE
    return _A_WEB_PAGE if _CLIPPED.search(front) else None
