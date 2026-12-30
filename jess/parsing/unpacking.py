"""
Unpacking an archive, in the confined process (tech §2.9, §4.8): its files, one after the other, on the way out.

It writes frames, as the process has no file of its own: a letter, the length of what follows, and that. The parent puts
the files on the disk, and checks each frame as someone else's (`jess.parsing.archives`).
"""

import json
import posixpath
import re
import stat
import tarfile
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from typing import IO

from jess.parsing.model import ParseError, Problem

_CHUNK = 256 * 1024
_HEAD = 512
_ZIP = (b"PK\x03\x04", b"PK\x05\x06")
_GZIP = b"\x1f\x8b"
_TAR, _TAR_AT = b"ustar", 257
# What says that a zip is one document, such as Word's, an OpenDocument file, a book or a program
_ONE_DOCUMENT = {"[Content_Types].xml", "mimetype", "META-INF/MANIFEST.MF"}
_LEADS_OUT = re.compile(r"[/\\]|[A-Za-z]:")
_MOST_NAME = 4096
HEADER = 5


class Frame(Enum):
    # The path of the next file, then its content in pieces, then its end
    FILE = b"F"
    DATA = b"D"
    END = b"E"
    # Nothing more: all of it was there, it is no archive after all, or why it was given up
    DONE = b"."
    NOT_ONE = b"N"
    PROBLEM = b"P"


@dataclass(frozen=True)
class DumpLimits:
    """Of all there is in a dump, with the archives in it."""

    unpacked_bytes: int = 1024 * 1024 * 1024
    files: int = 50_000
    # Archives in archives
    depth: int = 5
    seconds: float = 3600


def may_be_archive(head: bytes) -> bool:
    """By the first `_HEAD` bytes. Opening it tells whether it is."""
    return head.startswith((*_ZIP, _GZIP)) or head[_TAR_AT:].startswith(_TAR)


def safe_path(name: str) -> str:
    """Where it goes in the folder. Refused when that is outside, whether or not it would come back in."""
    parts = [each for each in re.split(r"[/\\]", name) if each not in {"", "."}]
    if _LEADS_OUT.match(name) or ".." in parts or "\0" in name or len(name) > _MOST_NAME:
        raise ParseError(Problem.LEADS_OUTSIDE)
    return posixpath.join(*parts) if parts else ""


@dataclass(frozen=True)
class _Entry:
    path: str
    size: int
    content: IO[bytes]


def unpack(archive: IO[bytes], out: IO[bytes], limits: DumpLimits) -> None:
    """Every file in it, but those of the archives in it, which are files too: the parent has each unpacked in turn."""
    try:
        head = archive.read(_HEAD)
        archive.seek(0)
        entries = _zip(archive) if head.startswith(_ZIP) else _tar(archive, zipped=head.startswith(_GZIP))
        if entries is None:
            _write(out, Frame.NOT_ONE)
            return
        _send(entries, out, limits)
        _write(out, Frame.DONE)
    except ParseError as error:
        _write(out, Frame.PROBLEM, error.code.encode())
    except MemoryError:
        _write(out, Frame.PROBLEM, Problem.TOO_MUCH_MEMORY.encode())
    except Exception:  # noqa: BLE001 - each way to pack has its own errors for an archive that isn't as it should be
        _write(out, Frame.PROBLEM, Problem.DAMAGED.encode())


def _send(entries: Iterator[_Entry], out: IO[bytes], limits: DumpLimits) -> None:
    files = unpacked = 0
    for entry in entries:
        files, unpacked = files + 1, unpacked + entry.size
        if files > limits.files or unpacked > limits.unpacked_bytes:
            raise ParseError(Problem.TOO_MUCH_INSIDE)
        _write(out, Frame.FILE, json.dumps(entry.path).encode())
        given = 0
        while chunk := entry.content.read(_CHUNK):
            given += len(chunk)
            if given > entry.size:
                raise ParseError(Problem.DAMAGED)
            _write(out, Frame.DATA, chunk)
        if given != entry.size:
            raise ParseError(Problem.DAMAGED)
        _write(out, Frame.END)


def _write(out: IO[bytes], frame: Frame, content: bytes = b"") -> None:
    out.write(frame.value + len(content).to_bytes(HEADER - 1, "big") + content)
    out.flush()


def _zip(archive: IO[bytes]) -> Iterator[_Entry] | None:
    opened = zipfile.ZipFile(archive)
    entries = opened.infolist()
    if _ONE_DOCUMENT & {each.filename for each in entries}:
        return None
    if any(each.flag_bits & 1 for each in entries):
        raise ParseError(Problem.PROTECTED)
    return _of_zip(opened, entries)


def _of_zip(opened: zipfile.ZipFile, entries: list[zipfile.ZipInfo]) -> Iterator[_Entry]:
    for each in entries:
        # As it is written there: `filename` is cut at a NUL
        path, kind = safe_path(each.orig_filename), stat.S_IFMT(each.external_attr >> 16)
        if kind not in {0, stat.S_IFREG, stat.S_IFDIR}:
            raise ParseError(Problem.NOT_A_FILE)
        if path and not each.is_dir() and kind != stat.S_IFDIR:
            with opened.open(each) as content:
                yield _Entry(path, each.file_size, content)


def _tar(archive: IO[bytes], *, zipped: bool) -> Iterator[_Entry] | None:
    try:
        opened = tarfile.open(fileobj=archive, mode="r:gz" if zipped else "r:")  # noqa: SIM115 - it ends with the process
    except tarfile.ReadError:
        # One file, packed alone
        return None
    return _of_tar(opened)


def _of_tar(opened: tarfile.TarFile) -> Iterator[_Entry]:
    for each in opened:
        path = safe_path(each.name)
        if not (each.isreg() or each.isdir()):
            raise ParseError(Problem.NOT_A_FILE)
        if path and each.isreg() and (content := opened.extractfile(each)) is not None:
            yield _Entry(path, each.size, content)
