"""Excel files: each sheet's rows as lines, their cells with a tab between. A formula gives its last result."""

from io import BytesIO

import openpyxl

from jess.parsing.budget import Budget, within


def read_workbook(budget: Budget, content: bytes, name: str) -> None:
    """`content`: an archive whose size the budget let through."""
    book = openpyxl.load_workbook(BytesIO(content), read_only=True, data_only=True, keep_links=False)
    for sheet in book.worksheets:
        # What it says of its own size may be anything
        sheet.reset_dimensions()  # pyright: ignore[reportAttributeAccessIssue] - of a sheet that is only read
        lines = (
            "\t".join("" if cell is None else _line(cell) for cell in row) for row in sheet.iter_rows(values_only=True)
        )
        budget.text(within(name, f"Sheet {sheet.title}"), "\n".join(said for line in lines if (said := line.rstrip())))


def _line(cell: object) -> str:
    return " ".join(str(cell).split())
