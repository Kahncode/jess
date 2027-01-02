"""
A page of the brain: Markdown with frontmatter, a short summary, facts, links, then its history (features §16).

    ---
    type: company
    ---
    A client since October, waiting for a revised quote.

    ## Facts
    - [[Marta]] is the person to write to (you said, 2026-11-03)
    - Pays invoices about 10 days late (worked out, 4 invoices)

    ## Links
    - [[Northwind]]

    ## History
    - First quote sent, 2026-10-20

A page is its lines, kept as they are: a change touches the lines it is about and no other, so a page written by hand
in any shape keeps every byte of the rest. Facts are the list under the heading `Facts`; what follows an entry,
indented, is part of it. Nothing inside a code block is a heading, an entry or a link.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from typing import Self

from jess.commands.brain.entries import ENTRY, Entry, line_break, marked
from jess.commands.brain.known import Confidence, Fact, Known, one_line, same_fact

FACTS, LINKS, HISTORY = "Facts", "Links", "History"
_KNOWN = frozenset(name.casefold() for name in (FACTS, LINKS, HISTORY))
BOM = "\ufeff"
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_LINK = re.compile(r"\[\[([^\[\]|#\n]+)(?:#[^\[\]|\n]*)?(?:\|[^\[\]\n]*)?\]\]")
_TYPE = re.compile(r"^type:[ \t]*[\"']?([\w -]{1,40}?)[\"']?[ \t]*$")


@dataclass(frozen=True)
class _Section:
    # Of its heading: what it holds goes from the line after
    start: int
    end: int
    name: str
    level: int


@dataclass(frozen=True)
class Page:
    lines: tuple[str, ...]

    @classmethod
    def read(cls, content: bytes) -> Self:
        # Bytes that aren't UTF-8 come back as they were
        return cls.of(content.decode("utf-8", errors="surrogateescape"))

    @classmethod
    def of(cls, text: str) -> Self:
        return cls(tuple(re.findall(r"[^\n]*\n|[^\n]+$", text)))

    @property
    def text(self) -> str:
        return "".join(self.lines)

    def content(self) -> bytes:
        return self.text.encode("utf-8", errors="surrogateescape")

    @cached_property
    def body(self) -> int:
        """The first line after the frontmatter."""
        if self.lines and self.lines[0].removeprefix(BOM).rstrip() == "---":
            for number, line in enumerate(self.lines[1:], start=1):
                if line.rstrip() == "---":
                    return number + 1
        return 0

    @cached_property
    def _prose(self) -> dict[int, str]:
        """The body's lines by number, without those of code blocks."""
        found: dict[int, str] = {}
        fence = ""
        for number in range(self.body, len(self.lines)):
            line = self.lines[number].removeprefix(BOM).rstrip()
            mark = FENCE.match(line)
            if fence:
                if mark and mark[1].startswith(fence) and line.strip() == mark[1]:
                    fence = ""
            elif mark:
                fence = mark[1]
            else:
                found[number] = line
        return found

    @cached_property
    def _sections(self) -> list[_Section]:
        headings = [(number, m) for number, line in self._prose.items() if (m := HEADING.match(line))]
        found = []
        for index, (start, match) in enumerate(headings):
            level = len(match[1])
            ends = (number for number, later in headings[index + 1 :] if len(later[1]) <= level)
            name = match[2].rstrip("# \t").casefold()
            found.append(_Section(start, next(ends, len(self.lines)), name, level))
        return found

    def _section(self, name: str) -> _Section | None:
        return next((s for s in self._sections if s.name == name.casefold()), None)

    @cached_property
    def _entries(self) -> list[Entry]:
        found: list[Entry] = []
        for start, line in self._prose.items():
            if not ENTRY.match(line):
                continue
            end = start + 1
            while end < len(self.lines) and self.lines[end].strip() and self.lines[end][0] in " \t":
                end += 1
            within = (s.name for s in reversed(self._sections) if s.start < start < s.end)
            section = next((name for name in within if name in _KNOWN), None)
            found.append(Entry(start, end, section, self.lines[start:end]))
        return found

    @property
    def own_headings(self) -> dict[int, str]:
        """The lines that start its facts, its links and its history, with which, in lower case."""
        return {each.start: each.name for each in self._sections if each.name in _KNOWN}

    def entries(self, name: str) -> list[Entry]:
        return [entry for entry in self._entries if entry.section == name.casefold()]

    # What it says

    @property
    def type(self) -> str | None:
        """What the frontmatter says it is."""
        return next((m[1] for line in self.lines[1 : self.body] if (m := _TYPE.match(line.rstrip()))), None)

    @property
    def summary(self) -> str:
        """What comes before the first section, without the page's title."""
        end = next((s.start for s in self._sections if s.level > 1), len(self.lines))
        titles = {s.start for s in self._sections}
        lines = (self.lines[number] for number in range(self.body, end) if number not in titles)
        return "".join(lines).removeprefix(BOM).strip()

    @property
    def facts(self) -> list[Fact]:
        return [entry.fact for entry in self.entries(FACTS)]

    @property
    def history(self) -> list[str]:
        return [one_line(entry.text) for entry in self.entries(HISTORY)]

    @property
    def links(self) -> list[str]:
        """The pages it names, `[[Marta]]` or `[[people/Marta|her]]`, once each."""
        lines = [*self.lines[1 : self.body], *self._prose.values()]
        return list(dict.fromkeys(name.strip() for line in lines for name in _LINK.findall(line) if name.strip()))

    @property
    def written(self) -> list[str]:
        """Its own lines: without the frontmatter, the headings and the blank ones."""
        return [line for each in self.lines[self.body :] if (line := each.strip()) and not HEADING.match(line)]

    # What changes it

    def with_new_facts_known(self, before: Page, known: Callable[[Fact], Known]) -> Page:
        """
        Every fact line that `before` doesn't have, with how Jess knows it from `known`.

        A line that was there, wherever it stood, is untouched, and keeps its own.
        """
        were = Counter(entry.as_written for entry in before.entries(FACTS))
        changed: dict[int, tuple[int, list[str]]] = {}
        for entry in self.entries(FACTS):
            if were[entry.as_written] > 0:
                were[entry.as_written] -= 1
                continue
            changed[entry.start] = entry.end, marked(entry, known(entry.fact))
        return self._replacing(changed)

    def with_fact(self, fact: Fact) -> Page:
        """The fact added, or how Jess knows it once it is there with a weaker claim to it."""
        there = next((e for e in self.entries(FACTS) if same_fact(e.fact.text, fact.text)), None)
        if there is not None:
            if there.fact.known.confidence.strength >= fact.known.confidence.strength:
                return self
            return self._replacing({there.start: (there.end, marked(there, fact.known))})
        return self.adding(FACTS, f"- {fact.text} {fact.known}")

    def with_link(self, name: str) -> Page:
        return self.adding(LINKS, f"- [[{name}]]")

    def with_links_to(self, name: str, leads: Callable[[str], bool]) -> Page:
        """The links that lead there, by the name they use, with this name; the rest of each stays."""

        def named(match: re.Match[str]) -> str:
            return match[0].replace(match[1], name, 1) if leads(match[1].strip()) else match[0]

        return self.changing_lines(lambda line: _LINK.sub(named, line))

    def changing_lines(self, change: Callable[[str], str]) -> Page:
        """Each line but those of code blocks, as `change` makes it."""
        prose = {*range(self.body), *self._prose}
        return Page(tuple(change(line) if at in prose else line for at, line in enumerate(self.lines)))

    def correcting(self, text: str, right: Fact) -> Page | None:
        """The fact's line replaced, and any other that said the same removed. None: no such fact."""
        there = self._saying(text, sections=(FACTS,))
        if not there:
            return None
        first = there[0]
        others = [e for e in there + self._saying(right.text, sections=(FACTS,)) if e != first]
        bullet = ENTRY.match(first.lines[0])
        line = f"{bullet[0] if bullet else '- '}{right.text} {right.known}{line_break(first.lines[-1])}"
        return self._replacing({e.start: (e.end, []) for e in others} | {first.start: (first.end, [line])})

    def forgetting(self, text: str) -> Page | None:
        """Without the fact, nor an entry of the history that says the same. None: no such fact."""
        if not self._saying(text, sections=(FACTS,)):
            return None
        return self._replacing({e.start: (e.end, []) for e in self._saying(text, sections=(FACTS, HISTORY))})

    def confirming(self, text: str, on: date) -> Page | None:
        """The fact, now something the user said, unless they had already. None: no such fact."""
        there = self._saying(text, sections=(FACTS,))
        said = Known(Confidence.STATED, on=on)
        weaker = [entry for entry in there if entry.fact.known.confidence is not Confidence.STATED]
        return self._replacing({e.start: (e.end, marked(e, said)) for e in weaker}) if there else None

    def _saying(self, text: str, *, sections: Sequence[str]) -> list[Entry]:
        return [entry for name in sections for entry in self.entries(name) if same_fact(entry.fact.text, text)]

    def _replacing(self, changed: Mapping[int, tuple[int, Sequence[str]]]) -> Page:
        """Those lines, by where they start and end, replaced."""

        def lines() -> Iterator[str]:
            number = 0
            while number < len(self.lines):
                end, new = changed.get(number, (number + 1, self.lines[number : number + 1]))
                yield from new
                number = end

        return Page(tuple(lines()))

    def without(self, entries: Sequence[Entry], lines: Sequence[int] = ()) -> Page:
        """`lines`: others to leave out, by number."""
        return self._replacing({at: (at + 1, []) for at in lines} | {e.start: (e.end, []) for e in entries})

    def adding_text(self, text: str, *, last: bool = False) -> Page:
        """Text of no section of the page's own, after its summary. `last`: after all that is there but its sections."""
        end_of_line = line_break(self.lines[0]) if self.lines else "\n"
        before = (s.start for s in self._sections if (s.name in _KNOWN if last else s.level > 1))
        at = next(before, len(self.lines))
        new = [f"{line.removesuffix('\r')}{end_of_line}" for line in text.strip("\r\n").split("\n")]
        if at > self.body and self.lines[at - 1].strip():
            new.insert(0, end_of_line)
        if at < len(self.lines):
            new.append(end_of_line)
        return self._inserting(at, new, end_of_line)

    def adding(self, name: str, entry: str) -> Page:
        """An entry added after the section's last, or in a new section, before the history."""
        end_of_line = line_break(self.lines[0]) if self.lines else "\n"
        section = self._section(name)
        if section is not None:
            entries = self.entries(name)
            at = entries[-1].end if entries else section.start + 1
            return self._inserting(at, [entry + end_of_line], end_of_line)
        after = (self._section(HISTORY), self._section(LINKS) if name == FACTS else None)
        at = min((s.start for s in after if s is not None), default=len(self.lines))
        new = [f"## {name}{end_of_line}", entry + end_of_line]
        if at > self.body and self.lines[at - 1].strip():
            new.insert(0, end_of_line)
        if at < len(self.lines):
            new.append(end_of_line)
        return self._inserting(at, new, end_of_line)

    def _inserting(self, at: int, new: list[str], end_of_line: str) -> Page:
        before = list(self.lines[:at])
        if before and not before[-1].endswith("\n"):
            before[-1] += end_of_line
        return Page((*before, *new, *self.lines[at:]))
