"""Tables as lines of cells, whose secrets are told by the name of their column (tech §4.8)."""

import csv
import io
from collections.abc import Iterator
from itertools import groupby

from jess.parsing.keys import REMOVED, is_secret_name, is_secret_under, may_be_secret_name
from jess.parsing.model import ParseError, Problem

# A name and its value
_PAIR = 2


def csv_lines(text: str) -> tuple[str, Iterator[list[str]]]:
    """What is between its cells, and its lines."""
    # The older ends of lines, which the reader refuses
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    first = text.lstrip().split("\n", 1)[0]
    delimiter = max(",;\t|", key=first.count)
    csv.field_size_limit(len(text) + 1)
    return delimiter, csv.reader(io.StringIO(text), delimiter=delimiter)


class _Columns:
    """The columns that hold secrets, from the line that names them on: there may be a title above it."""

    def __init__(self) -> None:
        self._names: dict[int, str] = {}
        self._started = False
        # Those something was taken out of
        self.found: dict[str, None] = {}

    def without(self, cells: list[str]) -> list[str]:
        filled = [at for at, each in enumerate(cells) if each.strip()]
        # "Password" beside its value, with no line of names above
        if len(filled) == _PAIR and is_secret_name(cells[filled[0]]) and not is_secret_name(cells[filled[1]]):
            name, at = cells[filled[0]], filled[1]
            cells = [self._clean(name, each) if n == at else each for n, each in enumerate(cells)]
            if self._started:
                return cells
        self._started = self._started or bool(filled)
        if self._names:
            return [self._clean(self._names[at], each) if at in self._names else each for at, each in enumerate(cells)]
        self._names = {at: each for at, each in enumerate(cells) if is_secret_name(each) or may_be_secret_name(each)}
        return cells

    def _clean(self, name: str, cell: str) -> str:
        if not is_secret_under(name, cell):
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
    """The same with a tab between two cells: a sheet, or a document, whose tables are the lines with one."""
    said: list[str] = []
    found: dict[str, None] = {}
    for in_table, group in groupby(text.split("\n"), key=lambda line: is_sheet or "\t" in line):
        columns, lines = _Columns(), list(group)
        said += ["\t".join(columns.without(line.split("\t"))) for line in lines] if in_table else lines
        found |= columns.found
    return "\n".join(said), list(found)
