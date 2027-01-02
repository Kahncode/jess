"""The rows of a table read by what was said once of its columns (tech §4.8)."""

import json
import uuid
from datetime import date
from typing import Any

import pytest

from jess.commands.importing.becoming import NewThing, Outcome, TaskBecomes
from jess.commands.importing.columns import Columns, Row, read_day, tasks_of
from jess.commands.items.common import Priority

COLUMNS = Columns(
    title="name",
    notes=("text",),
    due="when",
    repeats="every",
    repeat_rules={"each week": "FREQ=WEEKLY"},
    priority="p",
    priorities={"1": Priority.HIGH},
    labels="tags",
    project="list",
    step_of="parent",
    status="state",
    done=("closed",),
    paused=("later",),
)


def _read(*rows: dict[str, Any]) -> list[NewThing]:
    return tasks_of(
        COLUMNS, [Row(piece_id=uuid.uuid7(), external_id=each.get("id"), text=json.dumps(each)) for each in rows]
    )


def test_a_row_becomes_a_task_with_all_its_source_has() -> None:
    row = {"id": "1", "name": "Water  plants", "text": "Both rooms", "when": "04/03/2027", "every": "Each week"}
    (thing,) = _read(
        row | {"p": 1, "tags": "home, green", "list": "House", "state": "later"},
        {"name": "Fill the can", "parent": "1"},
    )
    assert thing.becomes == TaskBecomes(
        title="Water plants",
        notes="Both rooms",
        due=date(2027, 3, 4),
        repeats="FREQ=WEEKLY",
        priority=Priority.HIGH,
        labels=("home", "green"),
        project="House",
        someday=True,
        steps=("Fill the can",),
    )
    # The step goes with it: neither row is lost
    assert len(thing.piece_ids) == 2


def test_what_is_done_or_unread_is_said() -> None:
    done, nameless, odd = _read({"name": "Old", "state": "Closed"}, {"text": "?"}, {"name": "New", "when": "next moon"})
    # What is done is left out, with the task it would be: it can be taken back
    assert (done.outcome, done.becomes) == (Outcome.LEFT_OUT, TaskBecomes(title="Old"))
    assert (nameless.outcome, nameless.becomes) == (Outcome.LEFT_OUT, None)
    assert odd.outcome == Outcome.PROPOSED
    assert isinstance(odd.becomes, TaskBecomes)
    assert odd.becomes.due is None
    assert "next moon" in odd.why


@pytest.mark.parametrize(
    ("said", "day_first", "day"),
    [
        ("2027-03-04T10:00:00Z", True, date(2027, 3, 4)),
        ("03/04/2027", True, date(2027, 4, 3)),
        ("03/04/2027", False, date(2027, 3, 4)),
        ("March 4, 2027", True, date(2027, 3, 4)),
        ("31/02/2027", True, None),
        ("0001-01-01", True, None),
    ],
)
def test_a_day_is_read_or_not_guessed(said: str, day_first: bool, day: date | None) -> None:  # noqa: FBT001 - a case
    assert read_day(said, day_first=day_first) == day
