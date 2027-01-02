"""
What a week shows (features §10), each fact with its numbers, its days and what to try of it. Pure.

Nothing is said that isn't true of enough cases: one bad day, or three long tasks, is no pattern.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from jess.commands.coaching.trying import MODES, Try, limit_for
from jess.commands.items.common import Mode
from jess.commands.pace.happened import What
from jess.commands.pace.ratios import Finished, time_taken
from jess.commands.planning.offer_words import length_words
from jess.commands.planning.saying import DAYS
from jess.commands.routines.kinds import PartRow
from jess.db.pace_models import DayTime

WEEK, MONTH = timedelta(days=7), timedelta(days=28)
_LAST_WEEK, _LAST_MONTH = "In the last 7 days", "In the last 4 weeks"
# Done of what was planned: said from five tasks on, when a quarter or more wasn't
_PLANNED, _DONE_ENOUGH = 5, 0.75
_PUSHED_OUT = 3
_OVER_MINUTES, _OVER_DAYS = 15, 2
# Longer than said: what you only ticked tells half as much (`time_taken`)
_TASKS, _TOLD, _LONGER = 4, 3.0, 1.25
# Slipping: of so many cases, so many, at least half, and more than the rest does
_CASES, _SLIPPED, _HALF, _MORE = 6, 4, 0.5, 0.15


@dataclass(frozen=True)
class Fact:
    row: PartRow
    trial: Try | None = None


@dataclass(frozen=True)
class Case:
    """A task planned on a day, and what came of it there."""

    day: date
    mode: Mode | None
    what: What


def cases_of(times: Iterable[DayTime]) -> list[Case]:
    """A task planned twice on a day is one case: done, when any of it was."""
    found: dict[tuple[date, UUID], list[DayTime]] = defaultdict(list)
    for each in times:
        if each.item_id is not None and each.starts_at is not None:
            found[each.day, each.item_id].append(each)
    return [
        Case(day, Mode(those[0].mode) if those[0].mode else None, _what(those))
        for (day, _), those in sorted(found.items())
    ]


def _what(times: Sequence[DayTime]) -> What:
    seen = {each.what for each in times}
    return next(each for each in (What.DONE, What.SLIPPED, What.EVENT) if each in seen)


def _said(text: str, note: str, days: Iterable[date], *, untrusted: bool = False) -> PartRow:
    return PartRow(text=text, note=note, untrusted=untrusted, days=tuple(sorted(set(days))))


def planned_and_done(cases: Sequence[Case]) -> list[Fact]:
    """Of the last week."""
    found = []
    done = sum(each.what is What.DONE for each in cases)
    if len(cases) >= _PLANNED and done < len(cases) * _DONE_ENOUGH:
        found.append(Fact(_said(f"{done} of {len(cases)} planned tasks were done", _LAST_WEEK, _days(cases))))
    pushed = [each for each in cases if each.what is What.EVENT]
    if len(pushed) >= _PUSHED_OUT:
        said = f"{len(pushed)} planned tasks were pushed out by events"
        found.append(Fact(_said(said, _LAST_WEEK, _days(pushed))))
    return found


def overtime(times: Iterable[DayTime], limit: int | None, breaks: float, week: date, *, is_soft: bool) -> list[Fact]:
    """
    The whole days of the last week that held more than your limit, its meetings and breaks counted as a plan does.

    `is_soft`: a plan goes over it by itself, so there is something to try: for a week, only with your yes.
    """
    worked: dict[date, int] = defaultdict(int)
    whole = set()
    for each in times:
        if each.what == What.MEETINGS:
            whole.add(each.day)
        if each.what in {What.MEETINGS, What.DONE}:
            worked[each.day] += each.minutes
    if limit is None:
        return []
    over = {day: round(worked[day] * (1 + breaks)) - limit for day in whole}
    over = {day: minutes for day, minutes in over.items() if minutes >= _OVER_MINUTES}
    if len(over) < _OVER_DAYS:
        return []
    said = f"{len(over)} days went over your limit of {length_words(limit)}, the longest by {length_words(max(over.values()))}"
    return [Fact(_said(said, _LAST_WEEK, over), limit_for(week, minutes=limit) if is_soft else None)]


def takes_longer(
    finished: Sequence[Finished], titles: Mapping[UUID, str], outside: Iterable[UUID], most: int = 2
) -> list[Fact]:
    """The kinds of work, and the projects when their kind doesn't say it already, that take the longest against what was said."""
    taken: dict[tuple[Mode | None, UUID | None], list[tuple[Finished, float, float]]] = defaultdict(list)
    for each in finished:
        if each.said and (seen := time_taken(each)) is not None:
            for key in {(each.mode, None), (None, each.project_id)} - {(None, None)}:
                taken[key].append((each, seen.value, seen.weight))
    found: dict[tuple[Mode | None, UUID | None], tuple[float, PartRow]] = {}
    strangers = set(outside)
    for (mode, project), those in taken.items():
        ratio = sum(value for _, value, _ in those) / sum(each.said or 0 for each, _, _ in those)
        name = MODES[mode] if mode else titles.get(project) if project else None
        if name is None or len(those) < _TASKS or sum(weight for *_, weight in those) < _TOLD or ratio < _LONGER:
            continue
        said = f"{name}: {ratio:.1f} times as long as said, over {len(those)} tasks"
        days = (each.day for each, _, _ in those)
        found[mode, project] = ratio, _said(said, _LAST_MONTH, days, untrusted=project in strangers)
    modes = {mode for mode, _ in found if mode}
    told = [each for key, each in found.items() if key[0] or not _is_in(modes, taken[key])]
    return [Fact(row) for _, row in sorted(told, key=lambda each: (-each[0], each[1].text))[:most]]


def _is_in(modes: set[Mode], those: Iterable[tuple[Finished, float, float]]) -> bool:
    return all(each.mode in modes for each, _, _ in those)


def slips_most(cases: Sequence[Case], week: date) -> list[Fact]:
    """The weekday and the kind of work that slip the most. What an event took the place of is another matter."""
    counted = [each for each in cases if each.what is not What.EVENT]
    by_day = _worst(counted, lambda each: each.day.weekday())
    by_mode = _worst(counted, lambda each: each.mode)
    found = []
    if by_day is not None:
        weekday, those = by_day
        said = f"{_slipped(those)} of {len(those)} tasks planned on {DAYS[weekday]}s slipped"
        found.append(Fact(_said(said, _LAST_MONTH, _days(those)), _fewer(those, week, weekday=weekday)))
    if by_mode is not None:
        mode, those = by_mode
        said = f"{MODES[mode]}: {_slipped(those)} of {len(those)} planned tasks slipped"
        found.append(Fact(_said(said, _LAST_MONTH, _days(those)), _fewer(those, week, mode=mode)))
    return found


def _worst[K](cases: Sequence[Case], key: Callable[[Case], K | None]) -> tuple[K, list[Case]] | None:
    groups: dict[K, list[Case]] = defaultdict(list)
    for each in cases:
        if (of := key(each)) is not None:
            groups[of].append(each)
    found = []
    for of, those in groups.items():
        share, rest = _slipped(those) / len(those), len(cases) - len(those)
        others = (_slipped(cases) - _slipped(those)) / rest if rest else 0
        if len(those) >= _CASES and _slipped(those) >= _SLIPPED and share >= max(_HALF, others + _MORE):
            found.append((share, of, those))
    if not found:
        return None
    _, of, those = max(found, key=lambda each: (each[0], len(each[2])))
    return of, those


def _slipped(cases: Iterable[Case]) -> int:
    return sum(each.what is What.SLIPPED for each in cases)


def _days(cases: Iterable[Case]) -> set[date]:
    return {each.day for each in cases}


def _fewer(cases: Sequence[Case], week: date, weekday: int | None = None, mode: Mode | None = None) -> Try | None:
    """As many a day as got done. None when that is no fewer than were planned."""
    days = len(_days(cases))
    tasks = max(1, (len(cases) - _slipped(cases)) // days)
    return limit_for(week, tasks=tasks, weekday=weekday, mode=mode) if tasks * days < len(cases) else None
