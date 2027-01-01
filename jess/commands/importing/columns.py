"""
The rows of a table as tasks (tech §4.8): a model says once what each column means, and code reads every row by that.

What code can't read of a row, such as a date in words, isn't guessed: the thing says so.
"""

import json
import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from jess.commands.importing.becoming import NewThing, Outcome, TaskBecomes, left_out
from jess.commands.items.common import Priority
from jess.commands.series.commands import Rule
from jess.commands.series.rules import RuleError, check_rule

_Column = Annotated[str, StringConstraints(max_length=200)]
_NUMERIC = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
_WRITTEN = ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%Y/%m/%d")
_NO = frozenset({"", "0", "false", "no", "none", "null", "n"})
_NAMES = ("title", "name", "content", "text")
_LONGEST, _STEPS = 500, 50


class Columns(BaseModel):
    """The name of the column that holds each thing, and what the values of some mean."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    title: _Column
    notes: Annotated[tuple[_Column, ...], Field(max_length=10)] = ()
    due: _Column | None = None
    # 03/04 is the 3rd of April
    day_first: bool = True
    repeats: _Column | None = None
    # Its values as rules, `{"every week": "FREQ=WEEKLY"}`
    repeat_rules: Annotated[dict[str, Rule], Field(max_length=100)] = {}
    priority: _Column | None = None
    priorities: Annotated[dict[str, Priority], Field(max_length=100)] = {}
    labels: _Column | None = None
    project: _Column | None = None
    steps: _Column | None = None
    # The column with the id of the task it is a step of
    step_of: _Column | None = None
    status: _Column | None = None
    # The values of `status` that say it is done, and that it is paused
    done: Annotated[tuple[str, ...], Field(max_length=50)] = ()
    paused: Annotated[tuple[str, ...], Field(max_length=50)] = ()
    # A column that has something only once it is done, such as the day it was
    done_when_filled: _Column | None = None

    def named(self) -> set[str]:
        single = (self.title, self.due, self.repeats, self.priority, self.labels, self.project, self.steps)
        single += (self.step_of, self.status, self.done_when_filled)
        return {each for each in (*single, *self.notes) if each}


class Row(BaseModel):
    piece_id: UUID
    # Its id in the table, for its steps
    external_id: str | None
    text: str


def above_each(columns: Columns, rows: Sequence[Row]) -> dict[UUID, UUID]:
    """The row each step is of, for those whose row is here. One level: a step of a step stays a task of its own."""
    if columns.step_of is None:
        return {}
    named = {each.piece_id: _said(json.loads(each.text), columns.step_of) for each in rows}
    by_id = {each.external_id: each.piece_id for each in rows if each.external_id}
    found = {}
    for piece_id, name in named.items():
        above = by_id.get(name)
        if above is not None and above != piece_id and named[above] not in by_id:
            found[piece_id] = above
    return found


def tasks_of(columns: Columns, rows: Sequence[Row]) -> list[NewThing]:
    """One thing for each row, but a row that is a step of another here, which goes with it."""
    read = {each.piece_id: json.loads(each.text) for each in rows}
    steps: dict[UUID, list[tuple[UUID, str]]] = {}
    under: set[UUID] = set()
    for piece_id, above in above_each(columns, rows).items():
        done, title = _is_done(columns, read[piece_id]), _said(read[piece_id], columns.title)
        there = steps.setdefault(above, [])
        # Those past what one task holds are tasks of their own
        if not done and title and not _is_done(columns, read[above]) and len(there) < _STEPS:
            there.append((piece_id, title[:_LONGEST]))
            under.add(piece_id)
    return [
        _thing(columns, each.piece_id, read[each.piece_id], steps.get(each.piece_id, []))
        for each in rows
        if each.piece_id not in under
    ]


def _thing(columns: Columns, piece_id: UUID, row: dict[str, Any], under: list[tuple[UUID, str]]) -> NewThing:
    title = " ".join(_said(row, columns.title).split())
    if not title:
        return left_out([piece_id], "It has no title")
    unread: list[str] = []
    given: dict[str, Any] = {"title": title[:_LONGEST], "notes": _notes(columns, row, title)}
    if said := _said(row, columns.due):
        given["due"] = read_day(said, day_first=columns.day_first)
        unread += [] if given["due"] else [f'its date "{said[:80]}"']
    if (said := _said(row, columns.repeats)).casefold() not in _NO:
        given["repeats"] = _rule(columns, said)
        unread += [] if given["repeats"] else [f'how it repeats, "{said[:80]}"']
    given["priority"] = _by_value(columns.priorities, _said(row, columns.priority))
    given["labels"] = tuple(dict.fromkeys(each[:40] for each in _several(row.get(columns.labels or ""), r"[,;]")))[:20]
    given["project"] = _said(row, columns.project)[:200] or None
    own = [each[:_LONGEST] for each in _several(row.get(columns.steps or ""), r"\n")]
    # The rows last, so that each is told from the others by its place
    given["steps"] = (*own[: _STEPS - len(under)], *(step for _, step in under))
    given["someday"] = _is(columns.paused, _said(row, columns.status))
    done = _is_done(columns, row)
    why = "It is done already" if done else "It is paused there" if given["someday"] else "It is open there"
    why += f". I couldn't read {' and '.join(unread)}" if unread else ""
    try:
        becomes = TaskBecomes.model_validate(given)
    except ValidationError:
        return left_out([piece_id], "Something in this row can't be a task")
    # One that is done can still be taken back
    outcome = Outcome.LEFT_OUT if done else Outcome.PROPOSED
    return NewThing(piece_ids=(piece_id, *(each for each, _ in under)), becomes=becomes, why=why, outcome=outcome)


def _notes(columns: Columns, row: dict[str, Any], title: str) -> str:
    said = [_said(row, each).strip() for each in columns.notes]
    # A title too long for one goes on in the notes
    return "\n\n".join(each for each in ([title] if len(title) > _LONGEST else []) + said if each)[:100_000]


def _said(row: dict[str, Any], column: str | None) -> str:
    value = row.get(column) if column else None
    if value is None or isinstance(value, bool):
        return "" if value is None else str(value).lower()
    if isinstance(value, dict):
        # An object of another tool, such as `{"date": "2027-01-04"}` or `{"name": "Home"}`
        named = [value[each] for each in ("date", "string", *_NAMES) if value.get(each)]
        return str(named[0]) if named else ""
    if isinstance(value, list):
        return ", ".join(_several(value, r"[,;]"))
    return str(value).strip()


def _several(value: Any, between: str) -> list[str]:  # noqa: ANN401 - of any JSON
    """What a cell lists. Of steps as objects, those that aren't done."""
    if isinstance(value, dict):
        value = [value]
    if isinstance(value, list):
        open_ones = [each for each in value if not (isinstance(each, dict) and _ticked(each))]
        found = [_said({"it": each}, "it") for each in open_ones]
    else:
        found = re.split(between, str(value)) if value is not None else []
    return [" ".join(each.split()) for each in found if each.strip()]


def _ticked(step: dict[str, Any]) -> bool:
    return any(
        str(step.get(name, "")).casefold() not in _NO for name in ("done", "completed", "checked", "is_completed")
    )


def _is(values: Sequence[str], said: str) -> bool:
    return said.casefold() in {each.strip().casefold() for each in values}


def _is_done(columns: Columns, row: dict[str, Any]) -> bool:
    filled = _said(row, columns.done_when_filled).casefold() not in _NO
    return filled or (columns.status is not None and _is(columns.done, _said(row, columns.status)))


def _by_value[T](values: dict[str, T], said: str) -> T | None:
    return next((each for value, each in values.items() if value.strip().casefold() == said.casefold()), None)


def _rule(columns: Columns, said: str) -> str | None:
    """As the model said of that value, or a rule as calendars write one."""
    if found := _by_value(columns.repeat_rules, said):
        return found
    try:
        return check_rule(said.removeprefix("RRULE:")) if "FREQ=" in said else None
    except RuleError:
        return None


def read_day(said: str, *, day_first: bool) -> date | None:
    said = " ".join(said.split())
    try:
        found = date.fromisoformat(said[:10])
    except ValueError:
        found = _numeric(said, day_first=day_first) or _in_words(said)
    # A year nobody means is a sign that it was read wrong
    return found if found is not None and 2001 <= found.year < 2200 else None  # noqa: PLR2004


def _numeric(said: str, *, day_first: bool) -> date | None:
    if (there := _NUMERIC.match(said)) is None:
        return None
    one, other, year = (int(each) for each in there.groups())
    day, month = (one, other) if day_first else (other, one)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _in_words(said: str) -> date | None:
    for form in _WRITTEN:
        try:
            return datetime.strptime(said, form).date()  # noqa: DTZ007 - a day, in no zone
        except ValueError:
            continue
    return None
