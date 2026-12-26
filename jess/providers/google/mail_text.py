"""
An email's text, from its parts, and where what it quotes begins (tech §1.3).

In an email you sent, what it quotes is someone else's. Programs mark that in many ways, so everything from the first
mark on counts as quoted: an answer you wrote between the lines too. Better your words taken for another's than the
other way round.
"""

import re
from html.parser import HTMLParser

# `>`, or a line of dashes or underscores with or without words: "-----Original Message-----"
_QUOTED = re.compile(r"\s*(?:>|[-_*=\u2010-\u2015]{5})")
# "From: Marta Example <marta@example.com>", in any language
_HEADER = re.compile(r"\W{0,3}\w[^:@\n]{0,30}:\*{0,2}\s.*@")
# "On 24 Dec 2026 at 10:00, Marta Example <marta@example.com> wrote:", over up to three lines
_LINES_OF_INTRODUCTION = 3
_ENDS = (":", "\uff1a")

_NEW_LINE = frozenset(
    {"address", "blockquote", "br", "div", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "li", "ol", "p", "pre", "table"}
    | {"tr", "ul"}
)
_NO_TEXT = frozenset({"head", "script", "style", "title"})
_QUOTE_NAMES = re.compile(
    r"gmail_(?:quote|attr|extra)|moz-cite|yahoo_quoted|protonmail_quote|divRplyFwdMsg|appendonsend|OLK_SRC_BODY|"
    r"(?:reply|original|forwarded)[-_]?(?:message|intro|container)|WordSection\d+_quote",
    re.IGNORECASE,
)


def split_quoted(text: str) -> tuple[str, str]:
    """What comes before anything quoted, and the rest."""
    lines = text.splitlines(keepends=True)
    start = next((number for number in range(len(lines)) if _begins_quote(lines, number)), len(lines))
    return "".join(lines[:start]), "".join(lines[start:])


def _begins_quote(lines: list[str], number: int) -> bool:
    if _QUOTED.match(lines[number]) or _HEADER.match(lines[number]):
        return True
    return _introduces(lines, number)


def _introduces(lines: list[str], number: int) -> bool:
    """These lines, up to a blank one, end with a colon and name an address, or come just before a quoted line."""
    said = ""
    for ahead in range(number, min(number + _LINES_OF_INTRODUCTION, len(lines))):
        line = lines[ahead].strip()
        if not line:
            return False
        said += line
        if line.endswith(_ENDS):
            after = next((each for each in lines[ahead + 1 :] if each.strip()), "")
            if "@" in said or _QUOTED.match(after):
                return True
    return False


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.before: list[str] = []
        self.quoted: list[str] = []
        self._in_quote = False
        self._skipped = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _NO_TEXT:
            self._skipped += 1
        names = " ".join(value or "" for name, value in attrs if name in {"class", "id"})
        self._in_quote |= tag == "blockquote" or _QUOTE_NAMES.search(names) is not None
        self._break(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in _NO_TEXT and self._skipped:
            self._skipped -= 1
        self._break(tag)

    def handle_data(self, data: str) -> None:
        if not self._skipped:
            self._add(re.sub(r"\s+", " ", data))

    def _break(self, tag: str) -> None:
        if tag in _NEW_LINE:
            self._add("\n")

    def _add(self, text: str) -> None:
        (self.quoted if self._in_quote else self.before).append(text)


def split_html(html: str) -> tuple[str, str]:
    """The same, of an HTML text."""
    parser = _Text()
    parser.feed(html)
    parser.close()
    own, quoted = split_quoted(_tidy(parser.before))
    return own, "\n".join(part for part in (quoted, _tidy(parser.quoted)) if part)


def _tidy(parts: list[str]) -> str:
    lines = [line.strip() for line in "".join(parts).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
