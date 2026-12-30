"""
How a file of an unknown kind is built, without a word of it: what a reader for the kind is written from (tech §2.9).

The answer comes from a process that the file may have taken over, and goes to a model that writes code. So it has
numbers, the first four bytes, and names of the closed lists below, which the other side checks again: nothing in it can
hold an order.
"""

import re
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterator
from contextlib import suppress
from io import BytesIO
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

# What files in an archive end with, and what some are named. Any other is counted without its name
ENDINGS = frozenset(
    [
        "bin",
        "bmp",
        "css",
        "csv",
        "dat",
        "db",
        "dtd",
        "gif",
        "gz",
        "htm",
        "html",
        "ico",
        "ini",
        "jpeg",
        "jpg",
        "js",
        "json",
        "md",
        "mp3",
        "mp4",
        "ncx",
        "opf",
        "otf",
        "pdf",
        "plist",
        "png",
        "proto",
        "rels",
        "rtf",
        "smil",
        "sqlite",
        "svg",
        "tif",
        "tiff",
        "toml",
        "tsv",
        "ttf",
        "txt",
        "wav",
        "webp",
        "woff",
        "woff2",
        "xhtml",
        "xml",
        "xsd",
        "xsl",
        "yaml",
        "yml",
        "zip",
    ]
)
NAMES = frozenset(
    [
        "[Content_Types].xml",
        "META-INF/container.xml",
        "META-INF/manifest.xml",
        "content.xml",
        "document.json",
        "index.html",
        "index.json",
        "index.xml",
        "manifest.json",
        "manifest.xml",
        "meta.json",
        "meta.xml",
        "metadata.json",
        "mimetype",
        "settings.xml",
        "styles.xml",
    ]
)
START = 4
# Looked at from the start of the file, and said of it
_SAMPLE = 256 * 1024
_MOST_STRETCHES = 40
_MOST_ENTRIES = 10_000
_LEAST_UNPACKED = 16
_MOST_UNPACKED = 1024 * 1024
_FOUND = re.compile(
    rb"(?P<utf16>(?:[\t\n\r\x20-\x7e]\x00){4,})"
    rb"|(?P<text>(?:[\t\n\r\x20-\x7e]|[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}){4,})"
    rb"|(?P<zeros>\x00{8,})|(?P<zlib>\x78[\x01\x5e\x9c\xda])"
)
type Counted = Literal["u32le", "u32be", "u16le", "u16be", "u8"]
_NUMBERS: tuple[tuple[Counted, int, Literal["little", "big"]], ...] = (
    ("u32le", 4, "little"),
    ("u32be", 4, "big"),
    ("u16le", 2, "little"),
    ("u16be", 2, "big"),
    ("u8", 1, "big"),
)


def _of(known: frozenset[str]) -> AfterValidator:
    def check(name: str) -> str:
        if name not in known:
            msg = "a name of the file's own"
            raise ValueError(msg)
        return name

    return AfterValidator(check)


Count = Annotated[int, Field(ge=0, lt=2**63)]


class _Said(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Stretch(_Said):
    """Some bytes in a row of one sort."""

    at: Count
    length: Count
    holds: Literal["text", "utf16", "zeros", "zlib", "other"]
    # The number just before it that is its length
    counted_by: Counted | None = None


class Entries(_Said):
    """The files of an archive that end the same. None: with what isn't in the list."""

    ending: Annotated[str, _of(ENDINGS)] | None
    files: Count
    size: Count


class Shape(_Said):
    size: Count
    start: Annotated[str, StringConstraints(pattern=rf"^([0-9a-f]{{2}}){{0,{START}}}$")]
    entries: Annotated[list[Entries], Field(max_length=len(ENDINGS) + 1)] = []
    named: Annotated[list[Annotated[str, _of(NAMES)]], Field(max_length=len(NAMES))] = []
    stretches: Annotated[list[Stretch], Field(max_length=_MOST_STRETCHES)] = []


def shape_of(content: bytes) -> Shape:
    size, start = len(content), content[:START].hex()
    with suppress(zipfile.BadZipFile, ValueError, OverflowError):
        with zipfile.ZipFile(BytesIO(content)) as archive:
            there = archive.infolist()[:_MOST_ENTRIES]
        return Shape(size=size, start=start, entries=_entries(there), named=_named(there))
    stretches = [each for each, _ in zip(_stretches(content[:_SAMPLE]), range(_MOST_STRETCHES), strict=False)]
    return Shape(size=size, start=start, stretches=stretches)


def _entries(there: list[zipfile.ZipInfo]) -> list[Entries]:
    files, sizes = Counter[str | None](), Counter[str | None]()
    for each in there:
        if not each.is_dir():
            said = each.filename.rpartition(".")[2].lower()
            ending = said if said in ENDINGS else None
            files[ending] += 1
            sizes[ending] += each.file_size
    return [Entries(ending=ending, files=count, size=sizes[ending]) for ending, count in files.most_common()]


def _named(there: list[zipfile.ZipInfo]) -> list[str]:
    return sorted(NAMES & {each.filename for each in there})


def _stretches(sample: bytes) -> Iterator[Stretch]:
    done = look_from = 0
    while (found := _FOUND.search(sample, look_from)) is not None:
        stretch = _read(sample, found, done)
        if stretch is None:
            look_from = found.start() + 1
            continue
        if stretch.at > done:
            yield Stretch(at=done, length=stretch.at - done, holds="other")
        yield stretch
        done = look_from = stretch.at + stretch.length
    if done < len(sample):
        yield Stretch(at=done, length=len(sample) - done, holds="other")


def _read(sample: bytes, found: re.Match[bytes], done: int) -> Stretch | None:
    at, end = found.span()
    match found.lastgroup:
        case "zlib":
            if (length := _packed(sample[at:])) == 0:
                return None
            return Stretch(at=at, length=length, holds="zlib", counted_by=_counted(sample, done, at, length))
        case "zeros":
            return Stretch(at=at, length=end - at, holds="zeros")
        case "utf16":
            by = _counted(sample, done, at, end - at) or _counted(sample, done, at, (end - at) // 2)
            return Stretch(at=at, length=end - at, holds="utf16", counted_by=by)
        case _:
            return _text(sample, done, at, end)


def _text(sample: bytes, done: int, at: int, end: int) -> Stretch:
    """A letter at its start may be the end of its length, and one after it the start of the next one."""
    for first, last in ((at, end), (at + 1, end), (at, end - 1), (at + 1, end - 1)):
        if (by := _counted(sample, done, first, last - first)) is not None:
            return Stretch(at=first, length=last - first, holds="text", counted_by=by)
    return Stretch(at=at, length=end - at, holds="text")


def _counted(sample: bytes, done: int, at: int, length: int) -> Counted | None:
    for name, width, order in _NUMBERS:
        if at - width >= done and int.from_bytes(sample[at - width : at], order) == length:
            return name
    return None


def _packed(sample: bytes) -> int:
    """How many of these bytes are one zlib stream. 0: none."""
    stream = zlib.decompressobj()
    try:
        out = stream.decompress(sample, _MOST_UNPACKED)
    except zlib.error:
        return 0
    if len(out) < _LEAST_UNPACKED:
        return 0
    return len(sample) - len(stream.unused_data) if stream.eof else len(sample)
