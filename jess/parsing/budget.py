"""What one file may still give, shared by all that is inside it: an email's attachments, and theirs."""

import re
import zipfile
from io import BytesIO

from jess.parsing.model import Limits, ParseError, Part, Picture, Problem

_ENTRIES = 10_000
_LABEL = 300
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")


class Budget:
    def __init__(self, limits: Limits) -> None:
        self._limits = limits
        self._unpacked = self._characters = self._pages = self._pictures = 0
        self.parts: list[Part] = []

    def text(self, label: str, text: str) -> None:
        """Without what no database or model takes. Nothing for a text with no words."""
        clean = _clean(text)
        self._characters += len(clean)
        if self._characters > self._limits.characters:
            raise ParseError(Problem.TOO_MUCH_INSIDE)
        if clean.strip():
            self.parts.append(Part(label=_label(label), text=clean.strip("\n")))

    def picture(self, label: str, picture: Picture) -> None:
        self._pictures += 1
        if self._pictures > self._limits.pictures:
            raise ParseError(Problem.TOO_MANY_PAGES)
        self.parts.append(Part(label=_label(label), text="", picture=picture))

    def pages(self, count: int) -> None:
        self._pages += count
        if self._pages > self._limits.pages:
            raise ParseError(Problem.TOO_MANY_PAGES)

    def unpack(self, content: bytes) -> zipfile.ZipFile:
        """
        An archive that holds no more than is left, by what it says of itself.

        That is enough: `zipfile` never gives more of an entry than its stated size, nor unpacks far beyond it.
        """
        try:
            archive = zipfile.ZipFile(BytesIO(content))
        except zipfile.BadZipFile:
            raise ParseError(Problem.DAMAGED) from None
        entries = archive.infolist()
        self._unpacked += sum(each.file_size for each in entries)
        if len(entries) > _ENTRIES or self._unpacked > self._limits.unpacked_bytes:
            raise ParseError(Problem.TOO_MUCH_INSIDE)
        if any(each.flag_bits & 1 for each in entries):
            raise ParseError(Problem.PROTECTED)
        return archive


def _clean(text: str) -> str:
    valid = text.encode("utf-8", "replace").decode("utf-8")
    return _CONTROL.sub("", valid.replace("\r\n", "\n").replace("\r", "\n"))


def _label(label: str) -> str:
    return " ".join(_clean(label).split())[:_LABEL]


def within(name: str, label: str) -> str:
    """Where it is: "offer.pdf, Page 1"."""
    return ", ".join(each for each in (name, label) if each)
