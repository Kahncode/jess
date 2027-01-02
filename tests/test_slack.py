"""How far each item can slip: its latest end, worked out back from the due dates and the held times after it."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from jess.commands.planning.slack import LatestEnd, Slipping, latest_ends


def _day(number: float) -> datetime:
    return datetime(2027, 1, 1, tzinfo=UTC) + timedelta(days=number)


def _id(name: str) -> UUID:
    return UUID(bytes=name.encode().ljust(16, b"\0"))


def _item(name: str, planned: tuple[float, float] | None = None, **more: Any) -> Slipping:  # noqa: ANN401
    """`planned`, `due` and `takes` in days; `after` as the names, one letter each."""
    starts_at, ends_at = (_day(each) for each in planned) if planned else (None, None)
    return Slipping(
        id=_id(name),
        parent_id=_id(more["in_"]) if "in_" in more else None,
        starts_at=starts_at,
        ends_at=ends_at,
        length=timedelta(days=more.get("takes", 0)),
        due_at=_day(more["due"]) if "due" in more else None,
        held=more.get("held", False),
        after=frozenset(map(_id, more.get("after", ""))),
    )


CASES: dict[str, tuple[list[Slipping], dict[str, tuple[float, str] | tuple[float, str, bool]]]] = {
    # The day, whose it is, and True when that is its held time
    "nothing says when": ([_item("a", (0, 1)), _item("b", (2, 3), after="a")], {}),
    # Each leaves the time of all that comes after it
    "a chain": (
        [_item("a", (0, 1)), _item("b", (2, 4), after="a"), _item("c", (5, 6), after="b", due=10)],
        {"a": (7, "c"), "b": (9, "c"), "c": (10, "c")},
    ),
    "its own due date comes first": (
        [_item("a", (0, 1), due=3), _item("b", (2, 4), after="a", due=10)],
        {"a": (3, "a"), "b": (10, "b")},
    ),
    "planned too late": ([_item("a", (4, 5)), _item("b", (5, 7), after="a", due=6)], {"a": (4, "b"), "b": (6, "b")}),
    # The two before the meeting have the same room, whatever their own length; what comes before both, the least
    "two chains that meet": (
        [
            _item("s", (0, 1)),
            _item("a", (1, 2), after="s"),
            _item("b", (1, 5), after="s"),
            _item("m", (6, 7), after="ab", due=10),
        ],
        {"s": (5, "m"), "a": (9, "m"), "b": (9, "m"), "m": (10, "m")},
    ),
    "one before two chains": (
        [_item("a", (0, 1)), _item("b", (2, 3), after="a", due=20), _item("c", (2, 5), after="a", due=8)],
        {"a": (5, "c"), "b": (20, "b"), "c": (8, "c")},
    ),
    "a blocker without a date": (
        [_item("a", (0, 1)), _item("b", takes=2, after="a"), _item("c", (5, 6), after="b", due=10)],
        {"a": (7, "c"), "b": (9, "c"), "c": (10, "c")},
    ),
    "a held time never moves": (
        [_item("a", (0, 1)), _item("b", (2, 4), after="a"), _item("c", (5, 6), after="b", held=True, due=10)],
        {"a": (3, "c", True), "b": (5, "c", True), "c": (10, "c")},
    ),
    "the due date of what it is in": (
        [_item("p", due=10), _item("a", (0, 1), in_="p"), _item("b", (2, 4), in_="p", after="a")],
        {"p": (10, "p"), "a": (8, "p"), "b": (10, "p")},
    ),
    "before something with tasks in it": (
        [_item("a", (0, 1)), _item("p", after="a", due=10), _item("b", (2, 5), in_="p"), _item("c", (5, 6), in_="p")],
        {"a": (7, "p"), "p": (10, "p"), "b": (10, "p"), "c": (10, "p")},
    ),
    "after something with tasks in it": (
        [_item("p"), _item("a", (0, 1), in_="p"), _item("b", (2, 4), after="p", due=10)],
        {"p": (8, "b"), "a": (8, "b"), "b": (10, "b")},
    ),
}


@pytest.mark.parametrize("case", CASES)
def test_the_latest_each_can_end(case: str) -> None:
    items, expected = CASES[case]

    found = latest_ends(items)

    assert found == {
        _id(name): LatestEnd(_day(day), _id(because), held=bool(held))
        for name, (day, because, *held) in expected.items()
    }


def test_a_loop_through_what_things_are_in_still_ends() -> None:
    items = [_item("p", after="q"), _item("a", in_="p", due=5), _item("q"), _item("b", in_="q", after="a")]

    assert latest_ends(items)[_id("a")].at <= _day(5)


def test_a_chain_as_long_as_a_project_is_followed_to_its_end() -> None:
    ids = [UUID(int=number) for number in range(1, 2001)]
    day = timedelta(days=1)
    chain = [
        Slipping(each, length=day, after=frozenset(ids[index - 1 : index]), due_at=_day(0) if each == ids[-1] else None)
        for index, each in enumerate(ids)
    ]

    assert latest_ends(chain)[ids[0]].at == _day(0) - 1999 * day
