"""Word, Excel and PowerPoint files, which are archives of XML. Other archives are told apart, and not read."""

import posixpath
import re
import zipfile
from collections.abc import Iterator
from xml.etree import ElementTree as ET

from jess.parsing.budget import Budget, within
from jess.parsing.model import ParseError, Problem
from jess.parsing.sheets import read_workbook

_OFFICE = "application/vnd.openxmlformats-officedocument."
WORD, SHEETS, SLIDES = (
    f"{_OFFICE}{each}" for each in ("wordprocessingml.document", "spreadsheetml.sheet", "presentationml.presentation")
)
_ASIDE = ("header", "footer", "footnotes", "endnotes", "comments")
_BINARY_SHEETS = "application/vnd.ms-excel.sheet.binary.macroenabled.12"
# Said twice, taken out, or no words: an older drawing of the same, what was moved from here, a field's code
_SKIPPED = {"Fallback", "moveFrom", "del", "instrText", "fld"}
_CODE = re.compile(r"[a-z]+/[a-z0-9.+-]{1,100}")


def read(budget: Budget, content: bytes, name: str) -> tuple[str, bool]:
    with budget.unpack(content) as archive:
        files = set(archive.namelist())
        if "[Content_Types].xml" not in files:
            return _other(archive, files), False
        main = _main(archive)
        kind = _content_type(archive, main)
        if "wordprocessingml" in kind or "ms-word" in kind:
            _word(budget, archive, main, name)
            return WORD, True
        if "presentationml" in kind or "ms-powerpoint" in kind:
            _slides(budget, archive, main, name)
            return SLIDES, True
        if "sheet.binary" in kind:
            return _BINARY_SHEETS, False
        if "spreadsheetml" in kind or "ms-excel" in kind:
            read_workbook(budget, content, name)
            return SHEETS, True
        return "application/zip", False


def _other(archive: zipfile.ZipFile, files: set[str]) -> str:
    """An OpenDocument file and a book say what they are."""
    if "mimetype" in files:
        said = _content(archive, "mimetype").decode("ascii", "replace").strip()
        if _CODE.fullmatch(said):
            return said
    return "application/zip"


def _content(archive: zipfile.ZipFile, path: str) -> bytes:
    try:
        return archive.read(path)
    except (KeyError, zipfile.BadZipFile, NotImplementedError) as error:
        raise ParseError(Problem.DAMAGED) from error


def _xml(archive: zipfile.ZipFile, path: str) -> ET.Element:
    return ET.fromstring(_content(archive, path))  # noqa: S314 - confined, and expat stops entities that grow


def _links(archive: zipfile.ZipFile, path: str) -> dict[str, tuple[str, str]]:
    """What a part of the file points to: the kind and the path of each, by its id."""
    folder, name = posixpath.split(path)
    listed = posixpath.join(folder, "_rels", f"{name}.rels")
    if listed not in archive.namelist():
        return {}
    links = [each.attrib for each in _xml(archive, listed) if each.get("TargetMode") != "External"]
    return {
        each.get("Id", ""): (
            each.get("Type", "").rsplit("/", 1)[-1],
            posixpath.normpath(posixpath.join("/", folder, each.get("Target", ""))).lstrip("/"),
        )
        for each in links
    }


def _main(archive: zipfile.ZipFile) -> str:
    return next((path for kind, path in _links(archive, "").values() if kind == "officeDocument"), "")


def _content_type(archive: zipfile.ZipFile, path: str) -> str:
    types = _xml(archive, "[Content_Types].xml")
    ending = path.rsplit(".", 1)[-1]
    given = {
        each.get("PartName", "").lstrip("/"): each.get("ContentType", "") for each in types if _of(each) == "Override"
    }
    usual = {each.get("Extension", ""): each.get("ContentType", "") for each in types if _of(each) == "Default"}
    return (given.get(path) or usual.get(ending, "")).lower()


def _word(budget: Budget, archive: zipfile.ZipFile, main: str, name: str) -> None:
    budget.text(name, _words(_xml(archive, main)))
    for kind, path in _links(archive, main).values():
        if kind in _ASIDE:
            budget.text(within(name, kind.capitalize()), _words(_xml(archive, path)))


def _slides(budget: Budget, archive: zipfile.ZipFile, main: str, name: str) -> None:
    links = _links(archive, main)
    listed = [each for each in _xml(archive, main).iter() if _of(each) == "sldId"]
    ids = [value for each in listed for key, value in each.attrib.items() if key.endswith("}id")]
    slides = [links[each][1] for each in ids if each in links]
    budget.pages(len(slides))
    for number, path in enumerate(slides, start=1):
        label = within(name, f"Slide {number}")
        budget.text(label, _words(_xml(archive, path)))
        for kind, notes in _links(archive, path).values():
            if kind == "notesSlide":
                budget.text(f"{label}, notes", _words(_xml(archive, notes)))


def _of(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _words(element: ET.Element) -> str:
    lines = "".join(_said(element)).split("\n")
    return "\n".join(line for each in lines if (line := each.strip()))


def _said(element: ET.Element) -> Iterator[str]:
    """Each paragraph and each row of a table on its own line, the cells of a row with a tab between."""
    for each in element:
        match _of(each):
            case "t":
                yield each.text or ""
            case "tab":
                yield "\t"
            case "br" | "cr":
                yield "\n"
            case "tc":
                yield " ".join("".join(_said(each)).split()) + "\t"
            case kind if kind not in _SKIPPED:
                yield from _said(each)
                if kind in {"p", "tr"}:
                    yield "\n"
