"""
A release's version of a skill put together with yours (D173): from the one you started from, what is new is added.

Where both changed the same thing, yours stays, and it is said (`clash`). Blocking: git puts them together.
"""

import difflib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from jess.library.merging import merged
from jess.library.plain import without_code
from jess.skills.written import Content

_SHOWN = 3
_LINE = 160
NOTHING = "Nothing"


@dataclass(frozen=True)
class Together:
    content: Content
    # In plain words: what is new, and what stays yours
    different: str
    # The first place where something is new, as it is and as it would be
    before: str
    after: str
    # Both changed the same lines, or the example: yours are in it, and it is for you to say
    clash: bool


def together(base: Content, yours: Content, release: Content) -> Together:
    """Raises `OSError` when git can't be run. The result may be over a limit: whoever uses it checks."""
    ours, theirs = _plain(yours.text), _plain(release.text)
    text = merged(_plain(base.text), ours, theirs, ours_first=True)
    assert text is not None  # noqa: S101 - yours win, so nothing is left to choose
    clash = merged(_plain(base.text), ours, theirs) is None
    clash |= yours.example != base.example and release.example not in {base.example, yours.example}
    example = release.example if yours.example == base.example else yours.example
    content = Content(text.decode(), example)
    # What a card says of it: words, never a line of code
    was, now = _words(ours.decode()), _words(content.text or "")
    new, before, after = _new(was, now)
    if example != yours.example:
        new.append("its recorded example")
    kept = [each[2:] for each in difflib.ndiff(_words(_plain(base.text).decode()), was) if each.startswith("+ ")]
    said = f"New in this release: {_said(new)}\nStays as you wrote it: {_said(kept)}"
    return Together(content, said, before, after, clash)


def kept_against(base: list[str], yours: list[str], release: list[str]) -> Iterator[tuple[str, str | None]]:
    """Each line you wrote, and what the release wanted in the place of it, when it wanted something there."""
    theirs = [each for each in _opcodes(base, release) if each[0] != "equal"]
    for tag, start, end, from_, to in _opcodes(base, yours):
        if tag == "equal" or from_ == to:
            continue
        wanted = [
            line
            for _, first, last, new, until in theirs
            if max(start, first) < min(end, last) or (start, end) == (first, last)
            for line in release[new:until]
        ]
        lines = yours[from_:to]
        yield from ((each, None) for each in lines[:-1])
        yield lines[-1], " ".join(each.strip() for each in wanted) or None


def _opcodes(was: list[str], now: list[str]) -> Sequence[tuple[str, int, int, int, int]]:
    return difflib.SequenceMatcher(None, was, now, autojunk=False).get_opcodes()


def _words(text: str) -> list[str]:
    return list(without_code(text.splitlines()))


def _plain(text: str | None) -> bytes:
    """As git compares lines: an editor that ends them in another way changed nothing."""
    said = (text or "").replace("\r\n", "\n")
    return (said if said.endswith("\n") or not said else f"{said}\n").encode()


def _new(was: list[str], now: list[str]) -> tuple[list[str], str, str]:
    changes = [each for each in _opcodes(was, now) if each[0] != "equal"]
    new = [line for _, _, _, start, end in changes for line in now[start:end]]
    gone = [f"without “{line}”" for tag, start, end, _, _ in changes if tag == "delete" for line in was[start:end]]
    if not changes:
        return [], NOTHING, NOTHING
    _, from_was, to_was, from_now, to_now = changes[0]
    return new + gone, _shown(was[from_was:to_was]), _shown(now[from_now:to_now])


def _shown(lines: list[str]) -> str:
    return "\n".join(lines).strip()[:4_000].strip() or NOTHING


def _said(lines: list[str]) -> str:
    said = [each.strip()[:_LINE] for each in lines if each.strip()]
    more = len(said) - _SHOWN
    return "; ".join(said[:_SHOWN]) + (f"; and {more} more" if more > 0 else "") if said else "nothing"
