"""
The recordings and pictures you add: files in a folder of their own, outside the database, named by their capture's id.

What a file is comes from its first bytes, never from what the device says alone: both must agree.
"""

import os
import time
from collections.abc import Callable, Collection
from contextlib import suppress
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from uuid import UUID

from jess.commands.layer import CommandError
from jess.settings import get_settings

MEGABYTE = 1024 * 1024
# More than an hour as a browser records it, and any photo of a phone
MAX_RECORDING_BYTES, MAX_PICTURE_BYTES = 64 * MEGABYTE, 20 * MEGABYTE
# A file with no capture is one whose upload failed, once it is older than any upload takes
_LEFT_BEHIND_SECONDS = 3600
_PART = ".part"


class NoFolderError(CommandError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "no_captures_folder"

    def __init__(self) -> None:
        super().__init__("I have no folder to keep recordings and pictures in")


class FileTooLargeError(CommandError):
    status = HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    code = "too_large"

    def __init__(self, limit: int) -> None:
        super().__init__(f"This file is over the limit of {limit // MEGABYTE} MB")


class WrongTypeError(CommandError):
    status = HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    code = "wrong_type"

    def __init__(self) -> None:
        super().__init__("This file isn't a recording or a picture I can read, or isn't what it says it is")


@dataclass(frozen=True)
class FileType:
    """`names`: what a device may call it. `reader`: the only way the sound in it is read, none for a picture."""

    media_type: str
    names: frozenset[str]
    is_it: Callable[[bytes], bool]
    reader: str | None = None

    @property
    def limit(self) -> int:
        return MAX_RECORDING_BYTES if self.reader else MAX_PICTURE_BYTES


def _starts(*magic: bytes) -> Callable[[bytes], bool]:
    return lambda head: head.startswith(magic)


def _riff(form: bytes) -> Callable[[bytes], bool]:
    return lambda head: head[:4] == b"RIFF" and head[8:12] == form


def _brand(*brands: bytes) -> Callable[[bytes], bool]:
    return lambda head: head[4:8] == b"ftyp" and head[8:12] in brands


def _mp3(head: bytes) -> bool:
    # A tag, or a frame of layer III
    return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE6 == 0xE2)  # noqa: PLR2004


def _aac(head: bytes) -> bool:
    return len(head) > 1 and head[0] == 0xFF and head[1] & 0xF6 == 0xF0  # noqa: PLR2004


_HEIC = (b"heic", b"heix", b"mif1", b"msf1")
TYPES = (
    FileType("audio/webm", frozenset({"audio/webm", "video/webm"}), _starts(b"\x1a\x45\xdf\xa3"), "matroska"),
    FileType("audio/ogg", frozenset({"audio/ogg", "audio/opus", "application/ogg"}), _starts(b"OggS"), "ogg"),
    FileType(
        "audio/mp4",
        frozenset({"audio/mp4", "audio/x-m4a", "audio/m4a", "video/mp4"}),
        lambda head: head[4:8] == b"ftyp" and head[8:12] not in (*_HEIC, b"avif"),
        "mov",
    ),
    FileType("audio/wav", frozenset({"audio/wav", "audio/x-wav", "audio/wave"}), _riff(b"WAVE"), "wav"),
    FileType("audio/flac", frozenset({"audio/flac", "audio/x-flac"}), _starts(b"fLaC"), "flac"),
    FileType("audio/mpeg", frozenset({"audio/mpeg", "audio/mp3"}), _mp3, "mp3"),
    FileType("audio/aac", frozenset({"audio/aac", "audio/aacp"}), _aac, "aac"),
    FileType("image/jpeg", frozenset({"image/jpeg", "image/jpg"}), _starts(b"\xff\xd8\xff")),
    FileType("image/png", frozenset({"image/png"}), _starts(b"\x89PNG\r\n\x1a\n")),
    FileType("image/webp", frozenset({"image/webp"}), _riff(b"WEBP")),
    FileType("image/gif", frozenset({"image/gif"}), _starts(b"GIF87a", b"GIF89a")),
    FileType("image/heic", frozenset({"image/heic", "image/heif"}), _brand(*_HEIC)),
)


def type_of(content: bytes, said: str) -> FileType:
    """What the file is. Refused when its content isn't what its type says, or it is too large."""
    name = said.split(";", maxsplit=1)[0].strip().lower()
    found = next((each for each in TYPES if name in each.names and each.is_it(content[:16])), None)
    if found is None:
        raise WrongTypeError
    if len(content) > found.limit:
        raise FileTooLargeError(found.limit)
    return found


def reader_of(media_type: str) -> str | None:
    return next((each.reader for each in TYPES if each.media_type == media_type), None)


class CaptureFiles:
    """Each method blocks: call it in a thread."""

    def __init__(self, root: Path | None) -> None:
        if root is None:
            raise NoFolderError
        self._root = root

    @classmethod
    def configured(cls) -> CaptureFiles:
        return cls(get_settings().captures.root)

    def path(self, capture_id: UUID) -> Path:
        return self._root / str(capture_id)

    def save(self, capture_id: UUID, content: bytes) -> None:
        """Whole on the disk, or not there."""
        self._root.mkdir(parents=True, exist_ok=True)
        path = self.path(capture_id)
        part = path.with_suffix(_PART)
        with part.open("wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        part.replace(path)

    def sweep(self, kept: Collection[UUID], done: UUID) -> None:
        """Delete the file of a capture that is done with it, and any that a failed upload left behind."""
        if not self._root.is_dir():
            return
        names = {str(each) for each in kept}
        before = time.time() - _LEFT_BEHIND_SECONDS
        for path in self._root.iterdir():
            if path.name in names:
                continue
            with suppress(FileNotFoundError):
                if path.name == str(done) or path.stat().st_mtime < before:
                    path.unlink()
