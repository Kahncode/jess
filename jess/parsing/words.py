"""Files of plain text: HTML without its markup, and tables and text as they are."""

import csv
import re
from html.parser import HTMLParser

from jess.parsing.budget import Budget

_HTML = re.compile(
    r"\s*(?:<\?xml[^>]*>\s*)?(?:<!--.*?-->\s*)*<(?:!doctype\s+html|html|head|body|div|p|table)\b",
    re.IGNORECASE | re.DOTALL,
)
_HIDDEN = {"script", "style", "template", "noscript"}
_BLOCKS = {
    *("address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "footer", "form", "h1", "h2", "h3"),
    *("h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "title", "tr", "ul"),
}
_START = 4096
_SAMPLE_LINES = 20


def read(budget: Budget, text: str, name: str) -> str:
    """Its type."""
    if _HTML.match(text[:_START]):
        budget.text(name, of_html(text))
        return "text/html"
    budget.text(name, text)
    return "text/csv" if _is_table(text) else "text/plain"


class _Words(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []
        self._hidden: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:  # noqa: ARG002
        if tag in _HIDDEN:
            self._hidden.append(tag)
        elif tag in _BLOCKS:
            self.found.append("\n")
        elif tag in {"td", "th"}:
            self.found.append("\t")

    def handle_endtag(self, tag: str) -> None:
        if self._hidden and tag == self._hidden[-1]:
            self._hidden.pop()
        elif tag in _BLOCKS:
            self.found.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.found.append(re.sub(r"\s+", " ", data))


def of_html(text: str) -> str:
    words = _Words()
    words.feed(text)
    words.close()
    lines = (re.sub(r" *\t *", "\t", line).strip() for line in "".join(words.found).split("\n"))
    return "\n".join(line for line in lines if line)


def _is_table(text: str) -> bool:
    lines = [line for line in text.split("\n", _SAMPLE_LINES)[:_SAMPLE_LINES] if line.strip()]
    for delimiter in ",;\t|":
        try:
            widths = {len(row) for row in csv.reader(lines, delimiter=delimiter)}
        except csv.Error:
            continue
        if len(lines) > 1 and len(widths) == 1 and widths != {1}:
            return True
    return False
