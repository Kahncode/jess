"""Tables as lines of cells, whose secrets are told by the name of their column (tech §4.8)."""

import csv
import io
import re
from collections.abc import Iterator
from itertools import groupby

from jess.parsing.keys import REMOVED
from jess.parsing.model import ParseError, Problem
from jess.parsing.secret_names import (
    is_name_field,
    is_secret_name,
    is_secret_under,
    is_value_field,
    may_be_secret_name,
    named_beside,
)

# A name and its value
_PAIR = 2
# What is under the names of a table in Markdown
_RULE = re.compile(r"\s*:?-+:?\s*")


def csv_lines(text: str) -> tuple[str, Iterator[list[str]]]:
    """What is between its cells, and its lines."""
    # The older ends of lines, which the reader refuses
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    first = text.lstrip().split("\n", 1)[0]
    delimiter = max(",;\t|", key=first.count)
    csv.field_size_limit(len(text) + 1)
    return delimiter, csv.reader(io.StringIO(text), delimiter=delimiter)


def csv_rows(text: str, most: int) -> list[dict[str, str]] | None:
    """Its rows by the names in its first line. None: it has none, or too many."""
    try:
        lines = [row for row in csv_lines(text)[1] if any(row)]
    except csv.Error:
        return None
    if not 1 < len(lines) <= most + 1:
        return None
    names: list[str] = []
    for column, name in enumerate(lines[0], start=1):
        said = name.strip() or f"Column {column}"
        names.append(said if said not in names else f"{said} ({column})")
    return [
        dict(zip([*names, *(f"Column {n + 1}" for n in range(len(names), len(row)))], row, strict=False))
        for row in lines[1:]
    ]


class _Columns:
    """The columns that hold secrets, from the line that names them on: there may be a title above it."""

    def __init__(self) -> None:
        self._names: dict[int, str] = {}
        # The line that names them, when it has a name and a value: each line is then an entry of settings
        self._entry: list[str] = []
        self._started = False
        # Those something was taken out of
        self.found: dict[str, None] = {}

    def without(self, cells: list[str]) -> list[str]:
        if self._entry and (beside := named_beside(zip(self._entry, cells, strict=False))):
            values = {at for at, each in enumerate(self._entry) if is_value_field(each)}
            cells = [self._clean(beside, each) if at in values else each for at, each in enumerate(cells)]
        filled = [at for at, each in enumerate(cells) if each.strip()]
        # "Password" beside its value, with no line of names above
        if len(filled) == _PAIR and is_secret_name(cells[filled[0]]) and not is_secret_name(cells[filled[1]]):
            name, at = cells[filled[0]], filled[1]
            cells = [self._clean(name, each) if n == at else each for n, each in enumerate(cells)]
            if self._started:
                return cells
        self._started = self._started or bool(filled)
        if self._names or self._entry:
            return [self._clean(self._names[at], each) if at in self._names else each for at, each in enumerate(cells)]
        if any(map(is_name_field, cells)) and any(map(is_value_field, cells)):
            self._entry = cells
        self._names = {at: each for at, each in enumerate(cells) if is_secret_name(each) or may_be_secret_name(each)}
        return cells

    def _clean(self, name: str, cell: str) -> str:
        if _RULE.fullmatch(cell) or not is_secret_under(name, cell):
            return cell
        self.found[" ".join(name.split())] = None
        return REMOVED


def csv_without_columns(text: str) -> tuple[str, list[str]]:
    """A CSV read as one text, and the columns that held secrets."""
    delimiter, lines = csv_lines(text)
    columns, out = _Columns(), io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\n")
    try:
        writer.writerows(columns.without(line) for line in lines)
    except csv.Error:
        # What can't be searched is given to nobody
        raise ParseError(Problem.DAMAGED) from None
    return (out.getvalue(), list(columns.found)) if columns.found else (text, [])


def lines_without_columns(text: str, *, is_sheet: bool) -> tuple[str, list[str]]:
    """The same of a sheet, with a tab between two cells, or of a text, whose tables are lines with tabs or in Markdown."""
    if not is_sheet and "\t" not in text and "|" not in text:
        return text, []

    def between(line: str) -> str:
        """What is between its cells: nothing for a line that is of no table."""
        if is_sheet or "\t" in line:
            return "\t"
        return "|" if line.lstrip().startswith("|") else ""

    said: list[str] = []
    found: dict[str, None] = {}
    for cut, group in groupby(text.split("\n"), key=between):
        columns, lines = _Columns(), list(group)
        said += [cut.join(columns.without(line.split(cut))) for line in lines] if cut else lines
        found |= columns.found
    return "\n".join(said), list(found)
