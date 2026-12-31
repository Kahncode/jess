"""
The kind of a file Jess has no reader of its own for, by its first bytes and its name, and the script that reads it.

A reader is named by its kind, so nothing else has to remember which one reads what: `reader_of_epub_zip__epub`, or
`reader_of_515a5831__qzx` for one that starts with four bytes nobody knows.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

# What a file may say it is, as an archive with a "mimetype" does. It is the file's word, so any other is only its bytes
_KNOWN = frozenset(
    {
        "application/epub+zip",
        "application/gzip",
        "application/msword",
        "application/rtf",
        "application/vnd.etsi.asic-e+zip",
        "application/vnd.ms-excel",
        "application/vnd.ms-excel.sheet.binary.macroenabled.12",
        "application/vnd.ms-outlook",
        "application/vnd.ms-powerpoint",
        "application/vnd.oasis.opendocument.graphics",
        "application/vnd.oasis.opendocument.presentation",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.text-template",
        "application/vnd.rar",
        "application/vnd.recordare.musicxml",
        "application/x-7z-compressed",
        "application/x-krita",
        "application/x-ole-storage",
        "application/zip",
        "image/openraster",
    }
)
# They start files of many kinds: archives, the older Office files, and RIFF
_SHARED = frozenset({"zip", "x_ole_storage", "52494646", "00000000", ""})
# Too short to say anything but a kind
_ENDING = re.compile(r"\.([A-Za-z0-9]{1,8})")
_READER = re.compile(r"reader_of_(?P<start>[a-z0-9]+(?:_[a-z0-9]+)*)(?:__(?P<ending>[a-z0-9]{1,8}))?")
_START_LENGTH = 40
_NEAR_AT_MOST = 3


@dataclass(frozen=True)
class FileKind:
    # What it says it is, in short, or its first bytes
    start: str
    # Of its name, in lower case
    ending: str | None

    @property
    def reader(self) -> str:
        """The name of the script that reads it."""
        return f"reader_of_{self.start or 'nothing'}" + (f"__{self.ending}" if self.ending else "")


def kind_of(media_type: str, start: str, name: str) -> FileKind:
    """`start`: its first bytes, as hexadecimal digits."""
    said = _short(media_type) if media_type in _KNOWN else start
    ending = _ENDING.fullmatch(name[name.rfind(".") :]) if "." in name else None
    return FileKind(said, ending[1].lower() if ending else None)


def _short(media_type: str) -> str:
    said = media_type.partition("/")[2].removeprefix("vnd.")
    return re.sub(r"[^a-z0-9]+", "_", said)[:_START_LENGTH].strip("_")


def is_reader(script: str) -> bool:
    return _READER.fullmatch(script) is not None


def near(kind: FileKind, scripts: Iterable[str]) -> list[str]:
    """
    The readers of files that end the same, then of those that start the same: they may read this one too.

    Its own isn't among them.
    """
    found = {name: said for name in sorted(scripts) if (said := _READER.fullmatch(name)) and name != kind.reader}
    ends = [name for name, said in found.items() if kind.ending and said["ending"] == kind.ending]
    starts = [name for name, said in found.items() if said["start"] == kind.start and kind.start not in _SHARED]
    return list(dict.fromkeys([*ends, *starts]))[:_NEAR_AT_MOST]
