"""Unpacking a dump (tech §2.9, §4.8): no archive leads out of its folder, nor goes on without limit."""

import io
import json
import stat
import sys
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from jess.parsing import ParseError, parent
from jess.parsing.archives import Unpacking
from jess.parsing.unpacking import DumpLimits
from tests import file_samples as made
from tests.import_desk import tarred, zipped

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")

SMALL = DumpLimits(unpacked_bytes=2_000_000, files=20, depth=2)


async def _beat() -> None:
    pass


async def _unpack(folder: Path, content: bytes, name: str = "dump") -> dict[str, bytes]:
    files = folder / "déballé là"
    files.mkdir(parents=True)
    (folder / "added").write_bytes(content)
    unpacking = Unpacking(files, _beat, SMALL)
    try:
        await unpacking.add(folder / "added", name)
    finally:
        # Whatever it was, nothing is anywhere else, nor under a name of its own
        assert all(path.parent == files and path.name.isdigit() for path in _new_in(folder))
    return {each.path: (files / str(each.number)).read_bytes() for each in unpacking.found}


def _new_in(folder: Path) -> list[Path]:
    return [path for path in folder.rglob("*") if path not in {folder / "added", folder / "déballé là"}]


def _entry(name: str, kind: bytes, target: str = "") -> tarfile.TarInfo:
    entry = tarfile.TarInfo(name)
    entry.type, entry.linkname = kind, target
    return entry


def _linked_zip() -> bytes:
    link = zipfile.ZipInfo("notes")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr(link, "/etc")
    return archive.getvalue()


def _nested(depth: int) -> bytes:
    content = zipped({"a.md": "deep"})
    for _ in range(depth):
        content = zipped({"in.zip": content})
    return content


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (lambda: zipped({"a.md": "a" * 2_100_000}), "too_much_inside"),
        (lambda: tarred(("a.md", b"a" * 2_100_000)), "too_much_inside"),
        # Each holds less than there may be, but not all together
        (lambda: zipped({f"{n}.zip": zipped({"a": "a" * 900_000}) for n in range(3)}), "too_much_inside"),
        (lambda: zipped({f"{n}.md": "" for n in range(21)}), "too_much_inside"),
        (lambda: _nested(3), "too_much_inside"),
        (lambda: zipped({"../out.md": "x"}), "leads_outside"),
        (lambda: zipped({"notes/../../out.md": "x"}), "leads_outside"),
        (lambda: zipped({"/etc/out.md": "x"}), "leads_outside"),
        (lambda: zipped({"C:\\out.md": "x"}), "leads_outside"),
        (lambda: zipped({"notes\\..\\..\\out.md": "x"}), "leads_outside"),
        (lambda: tarred(("../out.md", b"x")), "leads_outside"),
        (lambda: tarred(("/etc/out.md", b"x")), "leads_outside"),
        # In an archive in it too
        (lambda: zipped({"in.zip": zipped({"../out.md": "x"})}), "leads_outside"),
        (lambda: tarred(_entry("notes", tarfile.SYMTYPE, "/etc")), "not_a_file"),
        (lambda: tarred(_entry("notes", tarfile.LNKTYPE, "../../secret")), "not_a_file"),
        (lambda: tarred(_entry("notes", tarfile.CHRTYPE)), "not_a_file"),
        (lambda: tarred(_entry("notes", tarfile.FIFOTYPE)), "not_a_file"),
        (_linked_zip, "not_a_file"),
        (lambda: zipped({"a.md": "one"})[:-30], "damaged"),
    ],
)
async def test_one_that_leads_outside_or_never_ends_is_refused(
    tmp_path: Path, content: Callable[[], bytes], code: str
) -> None:
    with pytest.raises(ParseError) as refused:
        await _unpack(tmp_path / "mes affaires", content())
    assert refused.value.code == code


async def test_archives_are_told_by_their_first_bytes_and_unpacked_with_those_in_them(tmp_path: Path) -> None:
    document = made.word(made.paragraph("An offer"))
    inner = zipped({"b.md": "two"})
    files = {"notes/a.md": b"one", "ideas/more.bin": inner, "offer.docx": document, "broken.zip": inner[:-30]}
    found = {"notes/a.md": b"one", "ideas/more.bin/b.md": b"two"}
    kept = {"offer.docx": document, "broken.zip": inner[:-30]}
    assert await _unpack(tmp_path / "zip", zipped(files)) == found | kept
    assert await _unpack(tmp_path / "tar", tarred(*((f"./{name}", each) for name, each in files.items()))) == (
        found | kept
    )
    # What isn't one is itself, a document that is a zip too
    assert await _unpack(tmp_path / "one", document, "offer.zip") == {"offer.zip": document}


@pytest.mark.parametrize("path", ["../out.md", "/etc/out.md"])
async def test_what_a_process_that_was_taken_over_says_is_checked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    said = json.dumps(path).encode()
    frame = b"F" + len(said).to_bytes(4, "big") + said
    monkeypatch.setattr(parent, "CHILD", ("-I", "-c", f"import sys; sys.stdout.buffer.write({frame!r})"))
    with pytest.raises(ParseError) as refused:
        await _unpack(tmp_path / "mes affaires", zipped({"a.md": "x"}))
    assert refused.value.code == "leads_outside"
