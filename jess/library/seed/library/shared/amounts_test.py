from decimal import Decimal

import pytest

from library.shared.amounts import read_amount, write_amount


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("1.234,56 €", "1234.56"),
        ("$1,234.56", "1234.56"),
        ("1 234,5 EUR", "1234.5"),
        ("CHF 1'234.50", "1234.50"),
        ("1.234.567", "1234567"),
        ("1.234", "1234"),
        ("0.125", "0.125"),
        ("12,5", "12.5"),
        ("-3.20", "-3.20"),
        ("-$5", "-5"),
        ("(45.00)", "-45.00"),
        ("7", "7"),
    ],
)
def test_reads_an_amount_as_people_write_it(text: str, amount: str) -> None:
    assert read_amount(text) == Decimal(amount)


@pytest.mark.parametrize("text", ["", "free", "3 or 4", "1,23,4", "1.2.3"])
def test_refuses_what_is_not_one_amount(text: str) -> None:
    with pytest.raises(ValueError, match="amount"):
        read_amount(text)


def test_writes_an_amount_for_a_country() -> None:
    assert write_amount(Decimal("1234.5")) == "1,234.50"
    assert write_amount(Decimal("-1234.5"), currency="€", thousands=".", mark=",") == "-1.234,50 €"
