"""
The user's theme on disk (tech §1.19).

`data/theme/draft/` is what uploads change; `data/theme/live/` is what Keep replaces, in one step.

A theme is CSS, fonts and images only, each under a size limit and all together under another. A file's name is one
plain segment, looked up in its folder: it can never reach outside it. Every function here is blocking; the API runs
them in a thread, one at a time.
"""

import re
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from jess.commands.layer import CommandError

FILE_LIMIT = 5 * 1024 * 1024
TOTAL_LIMIT = 20 * 1024 * 1024
ENTRY = "theme.css"

type Folder = Literal["draft", "live"]

# One segment: letters, digits, `.`, `_` and `-`, never starting with a dot, so never `..` nor a hidden file
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
# Beside `theme/`: Keep's copy before it becomes `live/`, and the old `live/` for the moment it is replaced
_KEEPING = ".keeping"
_PREVIOUS = ".previous"


def _css(content: bytes) -> bool:
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _starts(*magic: bytes) -> Callable[[bytes], bool]:
    return lambda content: content.startswith(magic)


def _webp(content: bytes) -> bool:
    return content[:4] == b"RIFF" and content[8:12] == b"WEBP"


def _avif(content: bytes) -> bool:
    return content[4:12] in {b"ftypavif", b"ftypavis"}


@dataclass(frozen=True)
class _Type:
    media_type: str
    # Whether the content is of that type, from its first bytes: a page or a script named `.png` is refused
    looks_right: Callable[[bytes], bool]


# CSS, fonts and images only. No SVG: it can hold a script, and a page could open it as a document
TYPES: dict[str, _Type] = {
    ".css": _Type("text/css; charset=utf-8", _css),
    ".woff2": _Type("font/woff2", _starts(b"wOF2")),
    ".woff": _Type("font/woff", _starts(b"wOFF")),
    ".ttf": _Type("font/ttf", _starts(b"\x00\x01\x00\x00", b"true")),
    ".otf": _Type("font/otf", _starts(b"OTTO")),
    ".png": _Type("image/png", _starts(b"\x89PNG\r\n\x1a\n")),
    ".jpg": _Type("image/jpeg", _starts(b"\xff\xd8\xff")),
    ".jpeg": _Type("image/jpeg", _starts(b"\xff\xd8\xff")),
    ".gif": _Type("image/gif", _starts(b"GIF87a", b"GIF89a")),
    ".webp": _Type("image/webp", _webp),
    ".avif": _Type("image/avif", _avif),
}


class ThemeError(CommandError):
    pass


class BadNameError(ThemeError):
    status = 422
    code = "theme_file_name"


class BadTypeError(ThemeError):
    status = 415
    code = "theme_file_type"


class TooLargeError(ThemeError):
    status = 413
    code = "theme_too_large"


class FileNotFoundInThemeError(ThemeError):
    status = 404
    code = "theme_file_not_found"


class NoEntryError(ThemeError):
    code = "theme_css_missing"


class NoDataFolderError(ThemeError):
    status = 503
    code = "no_data_folder"


@dataclass(frozen=True)
class ThemeFile:
    name: str
    size: int


@dataclass(frozen=True)
class Kept:
    """The live theme: when it was kept, and its files."""

    kept_at: datetime
    files: list[ThemeFile]


def _type_of(name: str) -> _Type:
    if not _NAME.fullmatch(name):
        msg = f"A theme's file name is one plain name, such as {ENTRY}: {name!r} isn't"
        raise BadNameError(msg)
    kind = TYPES.get(Path(name).suffix.lower())
    if kind is None:
        msg = f"A theme holds CSS, fonts and images only: {name} is none of them"
        raise BadTypeError(msg)
    return kind


def media_type(name: str) -> str:
    return _type_of(name).media_type


@dataclass(frozen=True)
class ThemeFolder:
    """`data/theme/`, under the data folder."""

    root: Path

    @classmethod
    def under(cls, data: Path | None) -> ThemeFolder:
        if data is None:
            msg = "No data folder is set (data.root), so there is no theme"
            raise NoDataFolderError(msg)
        return cls(data / "theme")

    def folder(self, which: Folder) -> Path:
        if which == "live" and not (self.root / "live").is_dir() and (self.root / _PREVIOUS).is_dir():
            # Keep is between its two renames, or stopped there: the old theme is still the live one
            return self.root / _PREVIOUS
        return self.root / which

    def files(self, which: Folder) -> list[ThemeFile]:
        folder = self.folder(which)
        if not folder.is_dir():
            return []
        found = [
            ThemeFile(path.name, path.stat().st_size)
            for path in folder.iterdir()
            if path.is_file() and _NAME.fullmatch(path.name) and Path(path.name).suffix.lower() in TYPES
        ]
        return sorted(found, key=lambda file: (file.name != ENTRY, file.name))

    def kept(self) -> Kept | None:
        files = self.files("live")
        if not files:
            return None
        folder = self.folder("live")
        newest = max((folder / file.name).stat().st_mtime for file in files)
        return Kept(datetime.fromtimestamp(newest, UTC), files)

    def path(self, which: Folder, name: str) -> Path:
        """The file `name` of a folder, refused unless it is a theme's file there."""
        _type_of(name)
        path = self.folder(which) / name
        if not path.is_file():
            msg = f"The theme has no {name}"
            raise FileNotFoundInThemeError(msg)
        return path

    def add(self, name: str, content: bytes) -> None:
        """Write a file of the draft, replacing one of that name: all of it, or nothing."""
        kind = _type_of(name)
        if len(content) > FILE_LIMIT:
            msg = f"{name} is over {FILE_LIMIT // (1024 * 1024)} MB, a theme's limit for one file"
            raise TooLargeError(msg)
        others = sum(file.size for file in self.files("draft") if file.name != name)
        if others + len(content) > TOTAL_LIMIT:
            msg = f"With {name}, the theme would be over {TOTAL_LIMIT // (1024 * 1024)} MB, its limit"
            raise TooLargeError(msg)
        if not kind.looks_right(content):
            msg = f"{name} isn't the file its name says"
            raise BadTypeError(msg)
        draft = self.root / "draft"
        draft.mkdir(parents=True, exist_ok=True)
        part = draft / f".{uuid.uuid4().hex}.part"
        part.write_bytes(content)
        part.replace(draft / name)

    def remove(self, name: str) -> None:
        self.path("draft", name).unlink()

    def keep(self) -> None:
        """
        Replace `live/` with a copy of `draft/`, in one step: until the last rename, `live/` is the old theme.

        Should any step fail, the old theme stays the live one.
        """
        files = self.files("draft")
        if ENTRY not in {file.name for file in files}:
            msg = f"A theme starts from its {ENTRY}: add one first"
            raise NoEntryError(msg)
        self._recover()
        live, keeping, previous = self.root / "live", self.root / _KEEPING, self.root / _PREVIOUS
        shutil.rmtree(keeping, ignore_errors=True)
        keeping.mkdir(parents=True)
        for file in files:
            # Without the draft's times: the newest one says when the theme was kept
            shutil.copyfile(self.root / "draft" / file.name, keeping / file.name)
        if live.exists():
            live.rename(previous)
        try:
            keeping.rename(live)
        except OSError:
            if previous.exists():
                previous.rename(live)
            raise
        shutil.rmtree(previous, ignore_errors=True)

    def _recover(self) -> None:
        """A Keep stopped between its renames: put the old theme back as `live/`."""
        live, previous = self.root / "live", self.root / _PREVIOUS
        if previous.exists():
            if live.exists():
                shutil.rmtree(previous)
            else:
                previous.rename(live)
