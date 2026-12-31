"""
The links of notes (features §4b): what each leads to in the dump, and to the page or the file it is now.

`[[Marta]]`, `[[people/Marta#Work|her]]`, `![[plan.png]]`, and `[her](people/Marta.md)`, as some apps write them. Only
the name in a link changes, when its note has another one here: the words it shows stay.
"""

import re
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from typing import Self
from urllib.parse import unquote

from jess.commands.brain.page import Page
from jess.commands.brain.paths import same_name

_WIKI = re.compile(r"\[\[([^\[\]|#\n]+)(#[^\[\]|\n]*)?(\|[^\[\]\n]*)?\]\]")
_PLAIN = re.compile(r"(!?)\[([^\[\]\n|]*)\]\(<?([^()<>\n]+?)(?: \"[^\"\n]*\")?>?\)")
_NOTE = re.compile(r"\.(?:md|markdown|txt)$", re.IGNORECASE)
_ELSEWHERE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|/|#)", re.IGNORECASE)


class Places[T]:
    """Things by where they are in a dump, found as a link of a file there names them."""

    def __init__(self) -> None:
        self._by_name: dict[str, list[tuple[tuple[str, ...], str, T]]] = defaultdict(list)

    def __bool__(self) -> bool:
        return bool(self._by_name)

    @classmethod
    def of(cls, found: Mapping[str, T]) -> Self:
        places = cls()
        for path, thing in found.items():
            parts = _parts(path)
            if parts:
                places._by_name[parts[-1]].append((parts, path, thing))
        return places

    def find(self, name: str, beside: str) -> T | None:
        """Of several of the name, the one in the folder of the file `beside`, else the one nearest to the top."""
        wanted, folder = _parts(name), _parts(beside)[:-1]
        if not wanted:
            return None
        there = [each for each in self._by_name.get(wanted[-1], ()) if each[0][-len(wanted) :] == wanted]
        first = min(there, key=lambda each: (each[0][:-1] != folder, len(each[0]), each[1]), default=None)
        return None if first is None else first[2]


def _parts(path: str) -> tuple[str, ...]:
    said = same_name(_NOTE.sub("", path.strip()))
    return tuple(each for each in said.split("/") if each not in {"", ".", ".."})


def named_in(page: Page) -> list[str]:
    """All that its links name, once each: notes, pictures and files."""
    found: list[str] = []

    def note(line: str) -> str:
        found.extend(match[1].strip() for match in _WIKI.finditer(line))
        found.extend(unquote(match[3]) for match in _PLAIN.finditer(line) if not _ELSEWHERE.match(match[3]))
        return line

    page.changing_lines(note)
    return list(dict.fromkeys(found))


def followed(page: Page, leads: Callable[[str], str | None]) -> Page:
    """The page with its links by the names `leads` gives. None: that one stays as it is."""

    def change(line: str) -> str:
        # In a table, the sign before the words shown would end its cell
        in_table = line.lstrip().startswith("|")

        def wiki(match: re.Match[str]) -> str:
            name = match[1].strip()
            if (now := leads(name)) is None:
                return match[0]
            shown = match[3] or ("" if in_table or now == name else f"|{name}")
            return f"[[{now}{match[2] or ''}{shown}]]"

        def plain(match: re.Match[str]) -> str:
            if match[1] or _ELSEWHERE.match(match[3]) or (now := leads(unquote(match[3]).partition("#")[0])) is None:
                return match[0]
            return f"[[{now}]]" if in_table or match[2] in {"", now} else f"[[{now}|{match[2]}]]"

        return _PLAIN.sub(plain, _WIKI.sub(wiki, line))

    return page.changing_lines(change)


def with_files(page: Page, paths: Sequence[str], files: Places[tuple[str, str]]) -> Page:
    """
    The files its notes show, linked under `Links`: once each, by the source that keeps them.

    `paths`: where the notes were. `files`: the address and the name of each.
    """
    text = page.text
    for name in named_in(page):
        found = next((there for path in paths if (there := files.find(name, path)) is not None), None)
        if found is not None and f"({found[0]})" not in text:
            shown = " ".join(re.sub(r"[\[\]|]", " ", found[1]).split()) or "File"
            page = Page.of(page.adding("Links", f"- [{shown}]({found[0]})").text)
            text = page.text
    return page
