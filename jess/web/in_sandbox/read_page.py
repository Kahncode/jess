"""
Fetches one address, follows no redirect, and prints what it found as JSON: the page as text, or where it leads.

No cookie, no key and no script. A PDF is left beside it, for the program of Jess that reads files.
"""

import gzip
import html
import io
import json
import re
import sys
import urllib.error
import urllib.request
import zlib
from html.parser import HTMLParser
from typing import override
from urllib.parse import quote, urljoin

_SECONDS = 20
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_NEVER = frozenset(
    {"script", "style", "noscript", "template", "svg", "iframe", "object", "nav", "footer", "dialog"}
    # A form's controls, never the form: some sites put their whole page in one
    | {"button", "select", "textarea"}
)
_BLOCKS = frozenset({"p", "div", "section", "article", "main", "header", "ul", "ol", "table", "tr", "br", "hr", "pre", "blockquote", "dl", "dt", "dd", "figure", "figcaption", "form", "fieldset"})  # fmt: skip
_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
# What is written where each begins
_BEFORE = (
    dict.fromkeys(_BLOCKS, "\n")
    | {each: f"\n\n{'#' * int(each[1])} " for each in _HEADINGS}
    | {"li": "\n- ", "td": " | ", "th": " | "}
)
# HTML lets these go without an end tag: what begins after them ends them, or the end of what they are in
_ROWS = frozenset({"tr", "tbody", "tfoot"})
_CELLS = _ROWS | {"td", "th"}
_TERMS = frozenset({"dt", "dd"})
_ENDED_BY = {
    "p": (_BLOCKS - {"br", "tr", "dt", "dd"}) | _HEADINGS | {"address", "aside", "details", "footer", "menu", "nav"},
    "li": frozenset({"li"}),
    "dt": _TERMS,
    "dd": _TERMS,
    "tr": _ROWS,
    "td": _CELLS,
    "th": _CELLS,
}
_AROUND = (_BLOCKS - {"p", "br", "hr"}) | _HEADINGS | _CELLS | {"li", "aside", "details", "menu", "body", "html"}
# Whose own items or rows are apart from those around them
_NESTS = frozenset({"ul", "ol", "menu", "dl", "table"})
_VOID = frozenset(
    {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "track"}
)
# A program's own kinds of text, as the description of an API is
_TEXTS = re.compile(r"application/(.*[+.-])?(json|xml|yaml|yml)")
_HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.IGNORECASE)
_CHARSET = re.compile(rb"<meta[^>]{0,200}charset\s*=\s*[\"']?([\w-]{1,40})", re.IGNORECASE)
# Not found, too slow, refused by the way out, or cut. A tuple, so an older Python of a developer's machine runs this
_UNREACHABLE = (OSError, EOFError, zlib.error, ValueError)
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/pdf,text/plain;q=0.9,*/*;q=0.5",
    "Accept-Language": "en,*;q=0.5",
    "Accept-Encoding": "gzip",
}


class _Page(HTMLParser):
    def __init__(self, address: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.parts = address, "", list[str]()
        self._in_title = False
        # What isn't shown: the element it began with, and those open in it
        self._skipped: list[str] = []
        self._link: str | None = None
        self._label: list[str] = []

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipped and not self._is_ended_by(tag):
            if tag not in _VOID:
                self._skipped.append(tag)
            return
        self._skipped = []
        given = {name: value or "" for name, value in attrs}
        hidden = "hidden" in given or given.get("aria-hidden") == "true" or _HIDDEN.search(given.get("style", ""))
        if tag in _NEVER or (hidden and tag not in _VOID):
            self._skipped = [tag]
        elif tag == "title":
            self._in_title = True
        elif tag == "base" and given.get("href"):
            self.base = urljoin(self.base, given["href"])
        elif tag == "a" and self._link is None:
            self._link, self._label = given.get("href", ""), []
        elif tag in _BEFORE:
            self._say(_BEFORE[tag])

    def _is_ended_by(self, tag: str) -> bool:
        """Whether what isn't shown ends where this begins, its own end tag left out."""
        return tag in _ENDED_BY.get(self._skipped[0], ()) and _NESTS.isdisjoint(self._skipped)

    @override
    def handle_endtag(self, tag: str) -> None:
        if tag in self._skipped:
            while self._skipped.pop() != tag:
                pass
            return
        if self._skipped and self._skipped[0] in _ENDED_BY and tag in _AROUND:
            self._skipped = []
        if self._skipped:
            return
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._link is not None:
            self._end_link()
        elif tag in _BLOCKS or tag in _HEADINGS:
            self._say("\n")

    @override
    def handle_data(self, data: str) -> None:
        if self._skipped:
            return
        if self._in_title:
            self.title += data
        else:
            self._say(re.sub(r"\s+", " ", data))

    def _say(self, words: str) -> None:
        (self.parts if self._link is None else self._label).append(words)

    def _end_link(self) -> None:
        link, label = self._link or "", "".join(self._label)
        self._link = None
        try:
            to = urljoin(self.base, link.strip()) if link and not link.startswith("#") else ""
        except ValueError:
            to = ""
        if to.startswith(("http://", "https://")) and label.strip():
            # None of what would end it, or be changed, where it is read: `jess.web.addresses` finds it whole
            to = re.sub(r"[\s()<>]", lambda each: quote(each.group()), to)
            self._say(f"[{' '.join(label.split())}]({to})")
        else:
            self._say(label)

    def text(self) -> str:
        if self._link is not None:
            self._end_link()
        lines = (" ".join(line.split()) for line in "".join(self.parts).split("\n"))
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class _Stay(urllib.request.HTTPRedirectHandler):
    """Whoever sent this program checks where a redirect leads, and asks again."""

    @override
    def redirect_request(self, *_: object, **__: object) -> None:  # pyright: ignore[reportIncompatibleMethodOverride]
        return None


def _unpacked(content: bytes, encoding: str, most: int) -> bytes:
    """No more than the most, however small it was packed."""
    if encoding != "gzip":
        return content
    with gzip.GzipFile(fileobj=io.BytesIO(content)) as packed:
        return packed.read(most + 1)


def _decoded(content: bytes, charset: str | None) -> str:
    named = _CHARSET.search(content[:4096])
    for name in (charset, named.group(1).decode() if named else None):
        try:
            return content.decode(name or "", "replace")
        except LookupError:
            continue
    return content.decode("utf-8", "replace")


def _fetched(address: str, most: int, most_text: int) -> dict[str, object]:
    asked = urllib.request.Request(address, headers=_HEADERS)  # noqa: S310 - checked, and the proxy reaches the web alone
    opener = urllib.request.build_opener(_Stay)
    try:
        answer = opener.open(asked, timeout=_SECONDS)
    except urllib.error.HTTPError as error:
        location = error.headers.get("Location") if error.code in _REDIRECTS else None
        return {"status": error.code, "location": location}
    with answer:
        content = answer.read(most + 1)
        kind, charset = answer.headers.get_content_type(), answer.headers.get_content_charset()
        content = _unpacked(content, answer.headers.get("Content-Encoding", "").strip().lower(), most)
    if len(content) > most:
        return {"status": 200, "problem": "too_big"}
    if kind == "application/pdf" or content.startswith(b"%PDF-"):
        with open("page.pdf", "wb") as file:  # noqa: PTH123
            file.write(content)
        return {"status": 200, "pdf": True}
    if kind in {"text/html", "application/xhtml+xml"}:
        page = _Page(address)
        page.feed(_decoded(content, charset))
        page.close()
        title, text = html.unescape(" ".join(page.title.split())), page.text()
    elif kind.startswith("text/") or _TEXTS.fullmatch(kind):
        title, text = "", _decoded(content, charset)
    else:
        return {"status": 200, "problem": "not_text"}
    return {"status": 200, "title": title[:300], "text": text[:most_text]}


if __name__ == "__main__":
    try:
        found = _fetched(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
    except _UNREACHABLE:
        found = {"status": 0, "problem": "unreachable"}
    print(json.dumps(found))  # noqa: T201 - its answer
