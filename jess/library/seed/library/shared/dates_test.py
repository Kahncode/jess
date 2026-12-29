from datetime import date

import pytest

from library.shared.dates import read_date


@pytest.mark.parametrize(
    "text",
    [
        "2026-03-04",
        "2026-03-04T10:15:00Z",
        "04/03/2026",
        "4.3.26",
        "4 March 2026",
        "4th of March 2026",
        "Mar 4, 2026",
        "Wednesday, March 4, 2026",
        "mercredi 4 mars 2026",
        "4 de marzo de 2026",
        "04-Mar-26",
    ],
)
def test_reads_a_date_as_people_write_it(text: str) -> None:
    assert read_date(text) == date(2026, 3, 4)


@pytest.mark.parametrize(
    ("text", "month"), [("1er février 2026", 2), ("1 août 2026", 8), ("1 enero 2026", 1), ("1 juillet 2026", 7)]
)
def test_knows_the_months_of_three_languages(text: str, month: int) -> None:
    assert read_date(text) == date(2026, month, 1)


def test_reads_the_month_first_when_told() -> None:
    assert read_date("03/04/2026", month_first=True) == date(2026, 3, 4)


@pytest.mark.parametrize("text", ["", "tomorrow", "4 March", "31/02/2026", "4 foo 2026"])
def test_refuses_what_is_not_a_date(text: str) -> None:
    with pytest.raises(ValueError, match=r"."):
        read_date(text)
