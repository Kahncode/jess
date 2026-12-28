"""Reads an amount of money or a number as people write it, such as 1.234,56 €, and writes one."""

import re
from decimal import Decimal

_NUMBER = re.compile(r"[-+]?\d(?:[\d.,'\s]*\d)?")
_GROUPED = re.compile(r"\d{1,3}(?:([.,' ])\d{3})(?:\1\d{3})*")
_NEGATIVE = re.compile(r"\(.*\)|.*\d\s*-", re.DOTALL)


def read_amount(text: str) -> Decimal:
    """
    Read the one number of the text, whatever currency is beside it.

    With one mark alone before exactly three digits, as in 1.234, it groups thousands, unless `0` is before it.
    """
    plain = text.strip().replace("\N{MINUS SIGN}", "-").replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
    plain = re.sub(r"([-+])\s*[^\d\s.,]*\s*(?=\d)", r"\1", plain)
    found = _NUMBER.findall(plain)
    if len(found) != 1:
        msg = f"Not one amount: {text!r}"
        raise ValueError(msg)
    number = " ".join(found[0].split())
    sign = -1 if number.startswith("-") or _NEGATIVE.fullmatch(plain) else 1
    whole, decimals = _split(number.lstrip("+-"), text)
    return sign * Decimal(f"{whole}.{decimals or '0'}" if decimals else whole)


def _split(number: str, text: str) -> tuple[str, str]:
    """Split it in its whole part and its decimals, as digits."""
    whole, decimals = number, ""
    mark = max(number.rfind("."), number.rfind(","))
    if mark >= 0 and not (_GROUPED.fullmatch(number) and not number.startswith("0")):
        whole, decimals = number[:mark], number[mark + 1 :]
    grouped = whole.isdigit() or _GROUPED.fullmatch(whole)
    if not grouped or (decimals and not decimals.isdigit()) or (mark >= 0 and number[mark] in whole and decimals):
        msg = f"Not an amount: {text!r}"
        raise ValueError(msg)
    return re.sub(r"\D", "", whole), decimals


def write_amount(
    amount: Decimal, *, currency: str = "", decimals: int = 2, thousands: str = ",", mark: str = "."
) -> str:
    """Write it with its thousands grouped: `1,234.56`, or `1.234,56 €` with the marks of another country."""
    number = f"{amount:,.{decimals}f}".translate({ord(","): thousands, ord("."): mark})
    return f"{number} {currency}".rstrip()
