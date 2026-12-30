"""
The process that reads files: `python -I -m jess.parsing.child LIMITS read|probe|unpack|sift`, started by its parent.

- `read`: the file comes on its standard input, and one `Reply` goes to its standard output (`jess.parsing.parent`).
- `unpack DUMP_LIMITS`: its standard input is an archive, whose files it sends one after the other; `sift`: files come one
  after the other, and what is in each is answered (`jess.parsing.archives`).

It loads all it needs, gives up everything else, and only then looks at what a file holds.
"""

import codecs
import contextlib
import importlib
import json
import pkgutil
import sys
from pathlib import Path
from typing import IO

# Never loaded, though they are there for others: openpyxl would take numpy, which starts threads, for nothing
for _name in ("numpy", "lxml", "defusedxml", "PIL"):
    sys.modules[_name] = None  # pyright: ignore[reportArgumentType]

import bz2  # noqa: E402, F401 - as above, for what an archive may be packed with
import email  # noqa: E402 - as above
import encodings  # noqa: E402 - as above
import gzip  # noqa: E402, F401 - as above
import lzma  # noqa: E402, F401 - as above

import openpyxl  # noqa: E402 - as above
import pypdf  # noqa: E402 - as above

from jess.parsing import kinds, probe, sifting, unpacking  # noqa: E402 - as above
from jess.parsing.confine import CantConfineError, confine, limit  # noqa: E402 - as above
from jess.parsing.model import Answered, Asked, Limits, ParseError, Problem, Reply  # noqa: E402 - as above
from jess.parsing.parent import CANT_CONFINE, cpu_seconds  # noqa: E402 - as above
from jess.parsing.shapes import shape_of  # noqa: E402 - as above

_UNUSED = ("encodings.mbcs", "encodings.oem", "encodings.cp65001", "encodings.idna")


def _load() -> None:
    """Every module the parsers may import as they go, and every way to write text that an email may name."""
    for package in (encodings, email, pypdf, openpyxl):
        for found in pkgutil.walk_packages(package.__path__, f"{package.__name__}."):
            if found.name in _UNUSED or ".tests" in found.name:
                continue
            with contextlib.suppress(ImportError):  # what an option of theirs would need
                importlib.import_module(found.name)
            if package is encodings:
                with contextlib.suppress(LookupError):
                    codecs.lookup(found.name.removeprefix("encodings."))


def _read(content: bytes, limits: Limits) -> Reply:
    try:
        parsed = kinds.read(content, limits)
        if not parsed.readable:
            parsed = parsed.model_copy(update={"shape": shape_of(content)})
        return Reply(parsed=parsed)
    except ParseError as error:
        return Reply(problem=Problem(error.code))
    except MemoryError:
        return Reply(problem=Problem.TOO_MUCH_MEMORY)
    except Exception:  # noqa: BLE001 - each parser has its own errors for a file that isn't as it should be
        return Reply(problem=Problem.DAMAGED)


def _sift(given: IO[bytes], limits: Limits) -> None:
    """Until there are no more: the length of what is asked, that, and the file. Then the answer, after its length."""
    while head := given.read(sifting.LENGTH):
        asked = Asked.model_validate_json(given.read(int.from_bytes(head, "big")))
        content = given.read(asked.size)
        try:
            answer = Answered(sifted=sifting.sift(content, asked, limits)).model_dump_json().encode()
        except ParseError as error:
            answer = Answered(problem=Problem(error.code)).model_dump_json().encode()
        except MemoryError:
            answer = Answered(problem=Problem.TOO_MUCH_MEMORY).model_dump_json().encode()
        except Exception:  # noqa: BLE001 - as when reading one
            answer = Answered(problem=Problem.DAMAGED).model_dump_json().encode()
        sys.stdout.buffer.write(len(answer).to_bytes(sifting.LENGTH, "big") + answer)
        sys.stdout.buffer.flush()


def _go_through(action: str, limits: Limits, asked: list[str]) -> None:
    """A dump. It ends without a word when it can't be confined, which the parent takes for that."""
    _load()
    # By its number: tarfile asks where a file with a name is, which this process can't
    with open(0, "rb", closefd=False) as archive:
        try:
            confine()
        except CantConfineError, OSError:
            sys.exit(CANT_CONFINE)
        if action == "sift":
            _sift(archive, limits)
            return
        unpacking.unpack(archive, sys.stdout.buffer, unpacking.DumpLimits(**json.loads(asked[0])))


def main() -> None:
    limits, action, *paths = Limits(**json.loads(sys.argv[1])), *sys.argv[2:]
    with contextlib.suppress(OSError):
        # The first to go when the container's memory runs out, before the worker
        Path("/proc/self/oom_score_adj").write_text("1000", encoding="ascii")
    limit(limits.memory_bytes, cpu_seconds(limits))
    if action in {"unpack", "sift"}:
        _go_through(action, limits, paths)
        return
    try:
        _load()
        content = sys.stdin.buffer.read()
        confine()
    except MemoryError:
        reply = Reply(problem=Problem.TOO_MUCH_MEMORY).model_dump_json()
    except CantConfineError, OSError:
        reply = Reply(problem=Problem.CANT_CONFINE).model_dump_json()
    else:
        try:
            reply = json.dumps(probe.tried(paths)) if action == "probe" else _read(content, limits).model_dump_json()
        except MemoryError:
            reply = Reply(problem=Problem.TOO_MUCH_MEMORY).model_dump_json()
    sys.stdout.write(reply)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
