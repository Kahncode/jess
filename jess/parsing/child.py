"""
The process that reads one file: `python -I -m jess.parsing.child LIMITS read|probe`, started by `jess.parsing.parent`.

The file comes on its standard input, and one `Reply` goes to its standard output. It loads all it needs, takes the
file in whole, gives up everything else, and only then looks at what the file holds.
"""

import codecs
import contextlib
import importlib
import json
import pkgutil
import sys
from pathlib import Path

# Never loaded, though they are there for others: openpyxl would take numpy, which starts threads, for nothing
for _name in ("numpy", "lxml", "defusedxml", "PIL"):
    sys.modules[_name] = None  # pyright: ignore[reportArgumentType]

import email  # noqa: E402 - as above
import encodings  # noqa: E402 - as above

import openpyxl  # noqa: E402 - as above
import pypdf  # noqa: E402 - as above

from jess.parsing import kinds, probe  # noqa: E402 - as above
from jess.parsing.confine import CantConfineError, confine, limit  # noqa: E402 - as above
from jess.parsing.model import Limits, ParseError, Problem, Reply  # noqa: E402 - as above
from jess.parsing.parent import cpu_seconds  # noqa: E402 - as above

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
        return Reply(parsed=kinds.read(content, limits))
    except ParseError as error:
        return Reply(problem=Problem(error.code))
    except MemoryError:
        return Reply(problem=Problem.TOO_MUCH_MEMORY)
    except Exception:  # noqa: BLE001 - each parser has its own errors for a file that isn't as it should be
        return Reply(problem=Problem.DAMAGED)


def main() -> None:
    limits, action, *paths = Limits(**json.loads(sys.argv[1])), *sys.argv[2:]
    with contextlib.suppress(OSError):
        # The first to go when the container's memory runs out, before the worker
        Path("/proc/self/oom_score_adj").write_text("1000", encoding="ascii")
    limit(limits.memory_bytes, cpu_seconds(limits))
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
