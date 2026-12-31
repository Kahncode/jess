"""What broke a script: what may be told of it, and apart from that, the data itself, which only a reader may see."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from jess.commands.library.recorded import Library
from jess.library import ruling, toolbox
from jess.library.crashes import Crash
from jess.library.mended import may_change
from jess.library.needing import all_needs
from jess.library.shapes import Part, lines, names_in, names_of, shape_of
from jess.library.tree import script_path

_MOST_READ = 30_000


@dataclass(frozen=True)
class Trouble:
    script: str
    crash: Crash
    parts: tuple[Part, ...]
    # What it was given, and what its calls answered. Someone else's words: only for a reader (`mending`)
    data: str = field(repr=False)


class What(StrEnum):
    MISSING = "missing"
    EMPTY = "empty"
    ANOTHER_FORMAT = "another_format"
    ANOTHER_ENCODING = "another_encoding"
    TOO_LONG = "too_long"


class Seen(BaseModel):
    """What a reader says of the data: a place code named, and one of five words."""

    model_config = ConfigDict(extra="forbid")
    part: int | None
    what: What


def trouble_of(script: str, crash: Crash, data: Mapping[str, object], library: Library) -> Trouble:
    """`data`: by names of code's own, each what the script had."""
    tools = [function_of for each in _tools(script, library) if (function_of := toolbox.function_of(each))]
    known = names_of(script, library.in_use) | {name for each in tools for name in names_in(each.encode())}
    if ruling.is_rule(library.in_use[script_path(script)]):
        known |= frozenset(names_in(ruling.contract()))
    return Trouble(
        script, crash, shape_of(dict(data), known), json.dumps(data, ensure_ascii=False, default=str)[:_MOST_READ]
    )


def _tools(script: str, library: Library) -> Sequence[str]:
    return all_needs(script_path(script), library.in_use).tools


def told(trouble: Trouble, library: Library, seen: Seen | None) -> str:
    """All that the run which mends it learns: code's words, and the library's own code."""
    said = [f"{script_path(trouble.script)} broke.", "", *trouble.crash.lines, "", "The data it had, as it is built:"]
    said += lines(trouble.parts) or ["- none"]
    if seen is not None:
        at = trouble.parts[seen.part].at if seen.part is not None else "one that nobody could tell"
        said += ["", f"A reader looked at the data. The part: {at}. What is odd about it: {seen.what.value}."]
    return "\n".join([*said, "", *_files(trouble.script, library)])


def _files(script: str, library: Library) -> list[str]:
    files = {
        path: library.in_use[path] for path in sorted(may_change(script, library.in_use)) if path in library.in_use
    }
    if ruling.is_rule(library.in_use[script_path(script)]):
        files[ruling.PATH] = ruling.contract()
    said = [f"{path}:\n\n{content.decode()}" for path, content in files.items()]
    tools = [code for each in _tools(script, library) if (code := toolbox.function_of(each))]
    return [*said, *(["What its tools take and give, in library/jess.py:", *tools] if tools else [])]
