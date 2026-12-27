"""The process that reads a file (tech §2.9, D149): stopped past its limits, and with no way out."""

import json
import sys
import zipfile
from collections.abc import Callable
from io import BytesIO, StringIO
from pathlib import Path

import pytest

from jess.parsing import Limits, ParseError, parent, parse
from jess.parsing.model import MEGABYTE
from jess.parsing.probe import print_probe
from tests import file_samples as made

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")

_LAST_COLUMN = '<row><c r="XFD1" t="inlineStr"><is><t>x</t></is></c></row>'


def _endless_sheet() -> bytes:
    """A few KB: each of its rows is 16,384 cells wide, which takes minutes to go through."""
    with zipfile.ZipFile(BytesIO(made.workbook())) as book:
        files: dict[str, str | bytes] = {name: book.read(name) for name in book.namelist()}
    names = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    files["xl/worksheets/sheet1.xml"] = (
        f"<worksheet {names}><sheetData>{_LAST_COLUMN * 200_000}</sheetData></worksheet>"
    )
    return made.zipped(files)


@pytest.mark.parametrize(
    ("content", "limits", "code"),
    [
        (_endless_sheet, Limits(seconds=4), "took_too_long"),
        (lambda: made.word("<w:p/>" * 2_000_000), Limits(memory_bytes=250 * MEGABYTE), "too_much_memory"),
        (
            lambda: made.word(made.paragraph("a" * 20 * MEGABYTE)),
            Limits(unpacked_bytes=10 * MEGABYTE),
            "too_much_inside",
        ),
        (lambda: made.pdf(*["Page"] * 3), Limits(pages=2), "too_many_pages"),
        (lambda: made.pdf(None, None), Limits(pictures=1), "too_many_pages"),
        (lambda: b"word " * 100, Limits(characters=400), "too_much_inside"),
        (lambda: b"word " * 100_000, Limits(output_bytes=1000), "too_much_inside"),
    ],
    ids=["hangs", "memory", "zip bomb", "pages", "scanned pages", "characters", "output"],
)
async def test_a_file_past_a_limit_is_stopped_and_the_next_is_read(
    tmp_path: Path, content: Callable[[], bytes], limits: Limits, code: str
) -> None:
    bad, good = tmp_path / "a bad é", tmp_path / "a good é"
    bad.write_bytes(content())
    good.write_bytes(b"Hello")
    with pytest.raises(ParseError) as refused:
        await parse(bad, limits)
    assert refused.value.code == code
    assert (await parse(good)).parts[0].text == "Hello"


@pytest.mark.parametrize("does", ["import os; os.abort()", "print('{\"parsed\": 1}')", "pass"])
async def test_one_that_crashes_or_answers_anything_else_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, does: str
) -> None:
    (tmp_path / "file").write_bytes(b"Hello")
    monkeypatch.setattr(parent, "CHILD", ("-I", "-c", does))
    with pytest.raises(ParseError) as refused:
        await parse(tmp_path / "file")
    assert refused.value.code == "stopped"


async def test_nothing_gets_out_of_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The network, files, programs and other processes; nor does anything of Jess's environment get in."""
    monkeypatch.setenv("DATABASE__URL", "postgresql://jess_app:password@localhost/jess")
    secret = tmp_path / "a secret é"
    secret.write_text("invented", encoding="utf-8")
    out, errors = StringIO(), StringIO()
    code = await print_probe([str(secret)], out, errors)
    found = json.loads(out.getvalue())
    assert (code, found["through"], errors.getvalue()) == (0, [], "")
    assert set(found["environment"]) <= {"LC_CTYPE"}


async def test_the_probe_sees_a_process_that_isnt_confined(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What the check above is worth: the same attempts get through without the filter."""
    unconfined = "import json, sys; from jess.parsing import probe; print(json.dumps(probe.tried(sys.argv[3:])))"
    # `true` would take its place, and answer nothing
    monkeypatch.setattr(parent, "CHILD", ("-I", "-c", f"import os; os.execv = lambda *_: None; {unconfined}"))
    readable, out = tmp_path / "x", StringIO()
    readable.write_text("x", encoding="utf-8")
    assert await print_probe([str(readable)], out, StringIO()) == 1
    through = set(json.loads(out.getvalue())["through"])
    assert {"a TCP socket", "starting a process", f"reading {readable}"} <= through
