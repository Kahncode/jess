"""
Text put on a page as it is (features §4b, §16): a note that becomes a page, or is added to one that is there.

No line of the page is changed, nor any of the text's: what the page has already isn't added twice, and the rest goes
where it belongs, facts among the facts, links among the links.
"""

from collections.abc import Mapping, Sequence
from datetime import date

from jess.commands.brain.entries import Entry, line_break
from jess.commands.brain.known import Confidence, Known, one_line, split_fact
from jess.commands.brain.page import FACTS, FENCE, HEADING, HISTORY, LINKS, Page

OWN = (FACTS, LINKS, HISTORY)


def closed(page: Page) -> Page:
    """What is added after a code block that nothing ends would be in it."""
    fence = ""
    for line in page.lines[page.body :]:
        fence = _fence_after(line, fence)
    return page.adding_text(fence, last=True) if fence else page


def _fence_after(line: str, fence: str) -> str:
    """The mark of the code block that is open after this line. Empty: none is."""
    mark = FENCE.match(line)
    if not fence:
        return mark[1] if mark else ""
    return "" if mark and mark[1].startswith(fence) and line.strip() == mark[1] else fence


def with_summary(page: Page, summary: str) -> Page:
    """After its title, before all it says."""
    if not (words := one_line(summary).lstrip("#-*+>`~=| ")):
        return page
    end = line_break(page.lines[0]) if page.lines else "\n"
    at = next((n for n in range(page.body, len(page.lines)) if page.lines[n].strip()), len(page.lines))
    titled = at < len(page.lines) and (found := HEADING.match(page.lines[at].rstrip())) and len(found[1]) == 1
    at += bool(titled)
    before = list(page.lines[:at])
    if before and not before[-1].endswith("\n"):
        before[-1] += end
    new = [end, f"{words}{end}"] if titled else [f"{words}{end}"]
    if at < len(page.lines) and page.lines[at].strip():
        new.append(end)
    return Page((*before, *new, *page.lines[at:]))


def with_note(page: Page, note: Page, *, by_line: bool = False) -> Page:
    """
    The page with what is new in the note.

    A paragraph, a list or a code block with anything new in it is added whole, so that it still reads as it did.
    `by_line`: the note is a later version of what the page came from, so of those only the lines that are new are.
    """
    page = closed(page)
    there = {line.rstrip() for line in page.lines}
    entries = {name: note.entries(name) for name in OWN}
    rest = note.without(
        [entry for some in entries.values() for entry in some], _headings_there(page, note, there, entries)
    )
    front = [line.rstrip() for line in note.lines[1 : max(note.body - 1, 0)] if line.strip()]
    text = [["```yaml", *front, "```"]] if not there.issuperset(front) else []
    text += _new_blocks(rest.lines[rest.body :], there, by_line=by_line)
    if text:
        page = page.adding_text("\n\n".join("\n".join(block) for block in text), last=True)
        page = closed(page)
    for name, some in entries.items():
        for entry in some:
            if not _has(page, name, entry):
                page = Page.of(page.adding(name, "\n".join(entry.as_written)).text)
    return page


def _headings_there(page: Page, note: Page, there: set[str], entries: Mapping[str, Sequence[Entry]]) -> list[int]:
    """Of the note's headings of facts, links and history, by line: those the page has, or gets with their list."""
    line_of = {at: note.lines[at].rstrip() for at in note.own_headings}
    gets = set[str]()
    for name, some in entries.items():
        made = f"## {name}"  # As `Page.adding` writes it
        mine = {line_of[at] for at, each in note.own_headings.items() if each == name.casefold()}
        if some and mine == {made} and name.casefold() not in page.own_headings.values():
            gets.add(made)
    return [at for at, line in line_of.items() if line in there or line in gets]


def _has(page: Page, name: str, entry: Entry) -> bool:
    """The same line there, whatever Jess wrote after it of how it is known."""
    return any(
        each.as_written == entry.as_written
        or (each.as_written[:-1] == entry.as_written[:-1] and _without_ending(each) == entry.as_written[-1])
        for each in page.entries(name)
    )


def _without_ending(entry: Entry) -> str:
    last = entry.as_written[-1]
    return last if split_fact(last)[1] is None else last[: last.rindex("(")].rstrip()


def _new_blocks(lines: Sequence[str], there: set[str], *, by_line: bool) -> list[list[str]]:
    found: list[list[str]] = []
    # A heading goes with what is under it: alone when the page has it nowhere
    heading: list[str] = []
    for block in _blocks(lines):
        new = [line for line in block if line not in there]
        if HEADING.match(block[0]):
            found += [heading] if heading and heading[0] not in there else []
            heading = block
        elif any(line.strip() for line in new):
            whole = not by_line or FENCE.match(block[0]) or block[0].lstrip().startswith("|")
            found += [*([heading] if heading else []), block if whole else new]
            heading = []
    return [*found, *([heading] if heading and heading[0] not in there else [])]


def _blocks(lines: Sequence[str]) -> list[list[str]]:
    """Its lines together as they are read: a heading alone, a code block whole, the others up to a blank line."""
    found: list[list[str]] = [[]]
    fence = ""
    for each in lines:
        line, before = each.rstrip("\r\n"), fence
        fence = _fence_after(line, fence)
        if before:
            found[-1].append(line)
            if not fence:
                found.append([])
        elif fence or HEADING.match(line):
            found.append([line])
            if not fence:
                found.append([])
        elif line.strip():
            found[-1].append(line)
        else:
            found.append([])
    return [block for block in found if block]


def claimed(page: Page, source: str, on: date) -> Page:
    """The page as someone else's words: each fact is their claim, and a line says so of all the rest."""
    known = Known(Confidence.CLAIMED, source, on)
    return claimed_facts(page, source, on).adding_text(f"From {one_line(source)} {known}", last=True)


def claimed_facts(page: Page, source: str, on: date) -> Page:
    """What a fact of theirs says of itself stays in it, and counts for nothing: only its last words do."""
    known = Known(Confidence.CLAIMED, source, on)
    changed: dict[int, str] = {}
    for entry in page.entries(FACTS):
        if entry.fact.known.confidence is not Confidence.CLAIMED:
            last = page.lines[entry.end - 1]
            changed[entry.end - 1] = f"{last.rstrip()} {known}{last[len(last.rstrip('\r\n')) :]}"
    return Page(tuple(changed.get(at, line) for at, line in enumerate(page.lines)))


def said_of_all(page: Page, source: str) -> bool:
    """Whether the page has that line already, whatever its day."""
    start = f"From {one_line(source)} (claimed by "
    return any(line.startswith(start) for line in page.lines)
