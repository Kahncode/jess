"""
The dates, times and amounts in a text a model writes for the screen (tech §1.16, §4.2).

It writes each as a marker with its plain value, which code checks here and the app shows in your locale:
`{{date:2026-12-28}}`, `{{time:2026-12-28T16:30}}`, `{{amount:11.40 EUR}}`.
"""

import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

_MARKER = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
_AMOUNT = re.compile(r"-?\d+(\.\d+)? [A-Z]{3}")


def _amount(value: str) -> None:
    if not _AMOUNT.fullmatch(value):
        raise ValueError(value)
    Decimal(value.split(" ", maxsplit=1)[0])


_READ: dict[str, Callable[[str], object]] = {
    "date": date.fromisoformat,
    "time": datetime.fromisoformat,
    "amount": _amount,
}


def broken_markers(text: str) -> list[str]:
    """The markers nothing can show: of no known kind, or whose value isn't one."""
    broken = []
    for found in _MARKER.finditer(text):
        kind, _, value = found.group(1).partition(":")
        try:
            _READ[kind.strip()](value.strip())
        except KeyError, ValueError, InvalidOperation:
            broken.append(found.group())
    return broken
