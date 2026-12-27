"""Reading each kind of file to text (tech §2.9, D149), as the app does: in the confined process."""

import sys
from io import BytesIO
from pathlib import Path

import av
import pytest

from jess.parsing import Limits, ParseError, parse
from jess.parsing.budget import Budget
from jess.parsing.office import SHEETS, SLIDES, WORD
from tests import file_samples as made

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    there = tmp_path / "my files é"
    there.mkdir()
    return there


async def _read(folder: Path, content: bytes, limits: Limits = Limits()) -> tuple[str, list[tuple[str, str]]]:  # noqa: B008
    path = folder / "a file"
    path.write_bytes(content)
    parsed = await parse(path, limits)
    assert parsed.readable
    return parsed.media_type, [(each.label, each.text) for each in parsed.parts]


_TABLE = "<w:tbl><w:tr><w:tc>{}</w:tc><w:tc>{}</w:tc></w:tr></w:tbl>".format(*map(made.paragraph, ("Paint", "120")))
_MOVED = f"<w:moveFrom>{made.paragraph('Gone')}</w:moveFrom>"


@pytest.mark.parametrize(
    ("content", "media_type", "parts"),
    [
        (made.pdf("Hello there", "Second"), "application/pdf", [("Page 1", "Hello there"), ("Page 2", "Second")]),
        (
            made.word(made.paragraph("The offer") + _TABLE + _MOVED),
            WORD,
            [("", "The offer\nPaint\t120"), ("Footnotes", "Without tax")],
        ),
        (made.workbook(), SHEETS, [("Sheet Budget", "Rent\t950.5\n\tZürich")]),
        (
            made.slides(),
            SLIDES,
            [("Slide 1", "Our offer"), ("Slide 1, notes", "Say hello first"), ("Slide 2", "Thank you")],
        ),
        (
            b"<!DOCTYPE html><title>Rates</title><script>alert(1)</script><p>From <b>2&nbsp;%</b>\n on</p>",
            "text/html",
            [("", "Rates\nFrom 2 % on")],
        ),
        (b"name;city\nAda;Bern\n", "text/csv", [("", "name;city\nAda;Bern")]),
        ("Grüezi, all.".encode("cp1252"), "text/plain", [("", "Grüezi, all.")]),
        ("Grüezi, 日本".encode("utf-16"), "text/plain", [("", "Grüezi, 日本")]),
    ],
    ids=["pdf", "word", "excel", "powerpoint", "html", "csv", "windows text", "utf-16"],
)
async def test_each_kind_is_read_as_what_it_is(
    folder: Path, content: bytes, media_type: str, parts: list[tuple[str, str]]
) -> None:
    assert await _read(folder, content) == (media_type, parts)


async def test_a_page_with_no_text_is_a_picture_and_a_blank_one_nothing(folder: Path) -> None:
    path = folder / "scan"
    path.write_bytes(made.pdf("", None, "Signed"))
    _, scan, signed = [None, *(await parse(path)).parts]
    assert scan is not None
    assert scan.picture is not None
    assert signed is not None
    assert (scan.label, scan.text, signed.label) == ("Page 2", "", "Page 3")
    with av.open(BytesIO(scan.picture.content), "r") as opened:
        frame = next(opened.decode(video=0)).to_ndarray(format="gray")
    # The square is black, from the bottom left, and the rest white
    assert (frame.shape, frame[600, 500], frame[100, 1500]) == ((1067, 1600), 0, 255)


async def test_an_email_gives_its_text_and_what_is_attached(folder: Path) -> None:
    picture = b"\x89PNG\r\n\x1a\n and more"
    inner = made.email(("offer.pdf", made.pdf("Total 120")))
    path = folder / "mail"
    path.write_bytes(
        made.email(
            ("fwd.eml", inner), ("photo", picture), ("old.doc", b"\0\1"), ("kept.pdf", made.pdf("No", protect="x"))
        )
    )
    parsed = await parse(path)
    said, *inside = parsed.parts
    assert parsed.media_type == "message/rfc822"
    head = "From: Ada Example <ada@example.com>\nTo: sam@example.org\nDate: Tue, 05 Jan 2027 10:00:00 +0100"
    assert said.text.startswith(f"{head}\nSubject: The offer for Zürich\n\nHere it is.\n")
    assert "in HTML" not in said.text
    assert "[old.doc: a kind of file I can't read yet]\n[kept.pdf: protected by a password]" in said.text
    assert [(each.label, each.text) for each in inside[1:]] == [
        ("fwd.eml, offer.pdf, Page 1", "Total 120"),
        ("photo", ""),
    ]
    assert inside[-1].picture is not None
    assert inside[-1].picture.content == picture


@pytest.mark.parametrize(
    ("content", "media_type"),
    [
        (b"\x7fELF\0\0\1", "application/octet-stream"),
        (made.zipped({"a.txt": "a"}), "application/zip"),
        (
            made.zipped({"mimetype": "application/vnd.oasis.opendocument.text"}),
            "application/vnd.oasis.opendocument.text",
        ),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "WordDocument".encode("utf-16-le"), "application/msword"),
    ],
)
async def test_another_kind_says_it_cant_be_read_yet(folder: Path, content: bytes, media_type: str) -> None:
    (folder / "a file").write_bytes(content)
    parsed = await parse(folder / "a file")
    assert (parsed.media_type, parsed.readable, parsed.parts) == (media_type, False, [])


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (made.pdf("Secret", protect="a password"), "protected"),
        (b"%PDF-1.4 and nothing else", "damaged"),
        (made.word("")[:-30], "damaged"),
    ],
)
async def test_a_file_that_cant_be_read_says_why(folder: Path, content: bytes, code: str) -> None:
    with pytest.raises(ParseError) as refused:
        await _read(folder, content)
    assert refused.value.code == code


def test_two_archives_share_what_may_be_unpacked() -> None:
    budget = Budget(Limits(unpacked_bytes=1500))
    budget.unpack(made.zipped({"a": "a" * 1000}))
    with pytest.raises(ParseError) as refused:
        budget.unpack(made.zipped({"a": "a" * 1000}))
    assert refused.value.code == "too_much_inside"
