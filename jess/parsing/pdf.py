"""
PDF: the text of each page, or a picture of a page that has none, as a scan.

The text is read by pypdf, in Python. A page is drawn by PDFium, which is C++: it only ever runs confined.
"""

import struct
import zlib
from io import BytesIO

import pypdf
import pypdfium2
from pypdf.errors import LimitReachedError

from jess.parsing.budget import Budget, within
from jess.parsing.model import ParseError, Picture, Problem

# Of the long side: small print is still clear to a model
_PIXELS = 1600
_WHITE = 0xF
# Each gray to one of 16, in the first and in the second half of a byte
_FIRST = bytes(each & 0xF0 for each in range(256))
_SECOND = bytes(each >> 4 for each in range(256))


def read(budget: Budget, content: bytes, name: str) -> None:
    try:
        reader = pypdf.PdfReader(BytesIO(content))
        # One that only limits printing opens with no password
        if reader.is_encrypted and not reader.decrypt(""):
            raise ParseError(Problem.PROTECTED)
        budget.pages(len(reader.pages))
        drawn: pypdfium2.PdfDocument | None = None
        for number, page in enumerate(reader.pages, start=1):
            label = within(name, f"Page {number}")
            if text := _text(page):
                budget.text(label, text)
                continue
            drawn = drawn or pypdfium2.PdfDocument(content)
            if (picture := _drawn(drawn, number - 1)) is not None:
                budget.picture(label, picture)
    except LimitReachedError:
        raise ParseError(Problem.TOO_MUCH_INSIDE) from None


def _text(page: pypdf.PageObject) -> str:
    try:
        return page.extract_text().strip()
    except LimitReachedError, MemoryError:
        raise
    except Exception:  # noqa: BLE001 - a page pypdf can't make out is drawn instead
        return ""


def _drawn(document: pypdfium2.PdfDocument, index: int) -> Picture | None:
    """None: the page is blank."""
    page = document[index]
    bitmap = page.render(scale=_PIXELS / max(*page.get_size(), 1), grayscale=True)  # pyright: ignore[reportArgumentType] - it takes any number
    pixels, width = bytes(bitmap.buffer), bitmap.width
    lines = [pixels[at : at + width] for at in range(0, bitmap.stride * bitmap.height, bitmap.stride)]
    page.close()
    if all(each >> 4 == _WHITE for each in set(pixels)):
        return None
    return Picture(media_type="image/png", content=_png(lines, width))


def _png(lines: list[bytes], width: int) -> bytes:
    """In 16 grays: half the size of 256, and as clear."""
    rows = b"".join(b"\0" + _packed(line) for line in lines)
    header = struct.pack(">IIBBBBB", width, len(lines), 4, 0, 0, 0, 0)
    chunks = ((b"IHDR", header), (b"IDAT", zlib.compress(rows, 6)), (b"IEND", b""))
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)) for kind, data in chunks
    )


def _packed(line: bytes) -> bytes:
    first, second = line[0::2].translate(_FIRST), line[1::2].translate(_SECOND).ljust((len(line) + 1) // 2, b"\0")
    return (int.from_bytes(first) | int.from_bytes(second)).to_bytes(len(first))
