"""Reads a table exported as text, whatever separates its columns, to rows by column name, and writes one."""

import csv
import io
from collections.abc import Mapping, Sequence

_SEPARATORS = ",;\t|"


def read_table(text: str) -> list[dict[str, str]]:
    """
    Read the rows, each by the names of the first line. A row's missing cells are empty.

    The separator is the one that splits the first line in the most columns.
    """
    lines = text.removeprefix("\ufeff").strip("\r\n")
    if not lines.strip():
        return []
    separator = max(_SEPARATORS, key=lambda each: len(next(csv.reader(io.StringIO(lines), delimiter=each))))
    names, *rows = csv.reader(io.StringIO(lines, newline=""), delimiter=separator)
    names = [name.strip() for name in names]
    if len(set(names)) != len(names):
        msg = f"Two columns have the same name: {', '.join(names)}"
        raise ValueError(msg)
    found: list[dict[str, str]] = []
    for number, row in enumerate(rows, start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) > len(names):
            msg = f"Row {number} has {len(row)} cells for {len(names)} columns"
            raise ValueError(msg)
        cells = [cell.strip() for cell in row] + [""] * (len(names) - len(row))
        found.append(dict(zip(names, cells, strict=True)))
    return found


def write_table(rows: Sequence[Mapping[str, object]], *, separator: str = ",") -> str:
    """Write the rows with their column names first, in the order they first appear."""
    names = list(dict.fromkeys(name for row in rows for name in row))
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, names, restval="", delimiter=separator, lineterminator="\n")
    if names:
        writer.writeheader()
        writer.writerows(rows)
    return out.getvalue()
