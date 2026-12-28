"""
The parts of a page you marked for Jess (tech §3.13).

Such as in the template of a journal:

    <!-- jess: how the week felt -->
    <!-- /jess -->

Each mark is a line of its own, which no reader of Markdown shows. On a page that has any, a run writes between the two
lines and nowhere else, whatever tool it uses: `jess.commands.brain.recorded` refuses the rest.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from jess.commands.brain.entries import line_break
from jess.commands.brain.page import Page
from jess.commands.layer import CommandError

_OPENS = re.compile(r"^\s*<!--\s*jess:\s*(\S.*?)\s*-->\s*$", re.IGNORECASE)
_CLOSES = re.compile(r"^\s*<!--\s*/jess\s*-->\s*$", re.IGNORECASE)


class OutsideMarksError(CommandError):
    status = 403
    code = "outside_the_marks"

    def __init__(self) -> None:
        super().__init__("On this page, I only write in the parts marked for me")


class NoSuchPlaceError(CommandError):
    status = 422
    code = "no_such_place"

    def __init__(self, names: list[str]) -> None:
        listed = ", ".join(f'"{name}"' for name in names)
        super().__init__(f"Name one of the parts marked for me: {listed}")


class MarkInTextError(CommandError):
    status = 422
    code = "mark_in_text"

    def __init__(self) -> None:
        super().__init__("What I write in a marked part holds no `<!--` nor `-->`")


@dataclass(frozen=True)
class _Place:
    name: str
    # The lines between its two marks: `start` to `end` left out
    start: int
    end: int


def _places(page: Page) -> Iterator[_Place]:
    """A mark that nothing closes before the next one marks nothing."""
    opened: tuple[str, int] | None = None
    for number in range(page.body, len(page.lines)):
        if (opens := _OPENS.match(page.lines[number])) is not None:
            opened = opens[1], number + 1
        elif opened is not None and _CLOSES.match(page.lines[number]):
            yield _Place(opened[0], opened[1], number)
            opened = None


def places(page: Page) -> list[str]:
    return [each.name for each in _places(page)]


def written_in(page: Page, name: str, text: str) -> Page:
    """The page with this text, and nothing else, in the first part of that name."""
    if "<!--" in text or "-->" in text:
        raise MarkInTextError
    wanted = " ".join(name.split()).casefold()
    place = next((each for each in _places(page) if " ".join(each.name.split()).casefold() == wanted), None)
    if place is None:
        raise NoSuchPlaceError(places(page))
    end = line_break(page.lines[place.start - 1])
    lines = [f"{line}{end}" for line in text.strip().splitlines()]
    return Page((*page.lines[: place.start], *lines, *page.lines[place.end :]))


def keeps_the_rest(was: bytes, now: Page | None) -> bool:
    """Whether all outside the marked parts is as it was. Always, for a page that has none."""
    before = Page.read(was)
    if not (marked := list(_places(before))):
        return True
    return now is not None and _rest(before, marked) == _rest(now, list(_places(now)))


def _rest(page: Page, marked: list[_Place]) -> list[str]:
    inside = {number for each in marked for number in range(each.start, each.end)}
    return [line for number, line in enumerate(page.lines) if number not in inside]
