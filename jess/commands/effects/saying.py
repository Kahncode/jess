"""How a warning names things: as text alone, on one line, and a few of many."""

import re
from collections.abc import Iterable

# How many are named, and how much of each name
_MOST, _LENGTH = 3, 60
# What Markdown would read as more than text
_MARKS = re.compile(r"[`*_\[\]<>\\~|]")


def listed(each: Iterable[str]) -> str:
    whole = list(each)
    named = whole if len(whole) <= _MOST + 1 else [*whole[:_MOST], f"{len(whole) - _MOST} more"]
    return " and ".join(filter(None, [", ".join(named[:-1]), named[-1]]))


def bold(name: str, length: int = _LENGTH) -> str:
    """On one line, as text alone, without what doesn't show."""
    shown = "".join(each if each.isprintable() else " " for each in _MARKS.sub(" ", name))
    name = " ".join(shown.split()) or "No title"
    return f"**{name if len(name) <= length else name[: length - 1].rstrip() + '…'}**"
