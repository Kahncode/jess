"""An entry of a list on a page of the brain (`jess.commands.brain.page`): its lines, and the fact it holds."""

import re
from dataclasses import dataclass

from jess.commands.brain.known import UNMARKED, Fact, Known, split_fact

ENTRY = re.compile(r"^[-*+][ \t]+(?=\S)")


@dataclass(frozen=True)
class Entry:
    """An entry of a list: its lines, `start` to `end` left out, and which of the page's own sections it is in."""

    start: int
    end: int
    section: str | None
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return ENTRY.sub("", " ".join(line.strip() for line in self.lines))

    @property
    def fact(self) -> Fact:
        text, known = split_fact(self.text)
        return Fact(text, known or UNMARKED)

    @property
    def as_written(self) -> tuple[str, ...]:
        """What makes it the same line as another: all but the spaces and the kind of line break at its end."""
        return tuple(line.rstrip() for line in self.lines)


def line_break(line: str) -> str:
    return "\r\n" if line.endswith("\r\n") else "\n"


def marked(entry: Entry, known: Known) -> list[str]:
    """Its lines, the last ending with how Jess knows it now, in the place of what it said before."""
    *first, last = entry.lines
    said = last.rstrip()
    if split_fact(said)[1] is not None:
        said = said[: said.rindex("(")].rstrip()
    ending = last[len(last.rstrip("\r\n")) :]
    return [*first, f"{said} {known}{ending}"]
