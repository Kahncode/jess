"""
A release's version of a skill put together with yours (D173): from the one you started from, what is new is added.

Where both changed the same thing, yours stays. Blocking: git puts them together.
"""

import difflib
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


def together(base: Content, yours: Content, release: Content) -> Together:
    """Raises `OSError` when git can't be run. The result may be over a limit: whoever uses it checks."""
    ours, theirs = _plain(yours.text), _plain(release.text)
    text = merged(_plain(base.text), ours, theirs, ours_first=True)
    assert text is not None  # noqa: S101 - yours win, so nothing is left to choose
    example = release.example if yours.example == base.example else yours.example
    content = Content(text.decode(), example)
    # What a card says of it: words, never a line of code
    was, now = _words(ours.decode()), _words(content.text or "")
    new, before, after = _new(was, now)
    if example != yours.example:
        new.append("its recorded example")
    kept = [each[2:] for each in difflib.ndiff(_words(_plain(base.text).decode()), was) if each.startswith("+ ")]
    said = f"New in this release: {_said(new)}\nStays as you wrote it: {_said(kept)}"
    return Together(content, said, before, after)


def _words(text: str) -> list[str]:
    return list(without_code(text.splitlines()))


def _plain(text: str | None) -> bytes:
    """As git compares lines: an editor that ends them in another way changed nothing."""
    said = (text or "").replace("\r\n", "\n")
    return (said if said.endswith("\n") or not said else f"{said}\n").encode()


def _new(was: list[str], now: list[str]) -> tuple[list[str], str, str]:
    changes = [
        each for each in difflib.SequenceMatcher(None, was, now, autojunk=False).get_opcodes() if each[0] != "equal"
    ]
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
