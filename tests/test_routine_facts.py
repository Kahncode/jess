"""What a routine's first lines may say (tech §3.13), told from rows that hold what anyone wrote."""

from datetime import datetime

import pytest

from jess.commands.routines.facts import PartToWord, RowsToWord, made_up
from jess.commands.routines.kinds import PartRow


@pytest.mark.parametrize(
    ("row", "said", "wrong"),
    [
        ("Alert: 10.0.0.5:8080 is down", "10.0.0.5:8080 is down, not 10.0.0.5:9090.", ["10.0.0.5:9090"]),
        ("Psalm 1.2:3", "Read 1.2:3.", []),
        ("At 1,5:30:00 or " + "9" * 5000 + ":30", "At 17:45.", ["17:45"]),
        ("Call at 09:30", "Call at 9:30, not 10:30.", ["10:30"]),
    ],
)
def test_numbers_anyone_wrote_with_a_colon_are_compared_never_an_error(row: str, said: str, wrong: list[str]) -> None:
    part = PartToWord(part="Messages to answer", rows=[PartRow(text=row, untrusted=True)])
    told = RowsToWord(routine="Morning brief", now=datetime(2026, 12, 24, 9), parts=[part])  # noqa: DTZ001 - as told
    assert made_up(said, told) == wrong
