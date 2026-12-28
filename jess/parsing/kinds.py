"""What a file is, told by its content alone, and who reads it."""

import re

from jess.parsing import mail, office, pdf, words
from jess.parsing.budget import Budget
from jess.parsing.model import Limits, Parsed, ParseError, Problem

UNKNOWN = "application/octet-stream"
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# The older Office files, by the name of a stream in them
_IN_OLE = (
    ("WordDocument", "application/msword"),
    ("Workbook", "application/vnd.ms-excel"),
    ("PowerPoint Document", "application/vnd.ms-powerpoint"),
    ("__substg1.0_", "application/vnd.ms-outlook"),
)
_OTHERS = (
    (b"{\\rtf", "application/rtf"),
    (b"\x1f\x8b", "application/gzip"),
    (b"7z\xbc\xaf\x27\x1c", "application/x-7z-compressed"),
    (b"Rar!\x1a\x07", "application/vnd.rar"),
)
_PDF_WITHIN = 1024
_BINARY = re.compile(rb"[\x00-\x08\x0e-\x1a\x1c-\x1f]")


def read(content: bytes, limits: Limits) -> Parsed:
    budget = Budget(limits)
    media_type, readable = read_into(budget, content, "", 0)
    return Parsed(media_type=media_type, readable=readable, parts=budget.parts)


def read_into(budget: Budget, content: bytes, name: str, depth: int) -> tuple[str, bool]:
    """Add its parts, under `name` for what is inside another file. Its type, and whether it can be read."""
    if b"%PDF-" in content[:_PDF_WITHIN]:
        pdf.read(budget, content, name)
        return "application/pdf", True
    if content.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return office.read(budget, content, name)
    if content.startswith(_OLE):
        return _in_ole(content), False
    if (other := next((media_type for magic, media_type in _OTHERS if content.startswith(magic)), None)) is not None:
        return other, False
    return _text_into(budget, content, name, depth)


def _text_into(budget: Budget, content: bytes, name: str, depth: int) -> tuple[str, bool]:
    if mail.is_email(content):
        mail.read(budget, content, name, depth, read_into)
        return "message/rfc822", True
    if (text := decoded(content)) is None:
        return UNKNOWN, False
    return words.read(budget, text, name), True


def has_magic(content: bytes) -> bool:
    """It says itself that it is of a kind, which no text does."""
    starts = (b"PK\x03\x04", b"PK\x05\x06", _OLE, *(magic for magic, _ in _OTHERS))
    return b"%PDF-" in content[:_PDF_WITHIN] or content.startswith(starts)


def _in_ole(content: bytes) -> str:
    if "EncryptedPackage".encode("utf-16-le") in content:
        # What Word and Excel make of a file with a password
        raise ParseError(Problem.PROTECTED)
    found = (media_type for name, media_type in _IN_OLE if name.encode("utf-16-le") in content)
    return next(found, "application/x-ole-storage")


def decoded(content: bytes) -> str | None:
    """None: it isn't text."""
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", "replace")
    if _BINARY.search(content):
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", "replace")
