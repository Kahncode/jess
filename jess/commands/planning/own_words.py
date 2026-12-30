"""
Your rules in your own words (features §7, tech §3.6): what each is given, and what it answered as rules of the solver.

A rule is asked about one task at a time, on the days planned, with your windows and calendars, in your local time. The
solver never runs its code: the answers are found here, by the digest of all that went in, or `UnansweredError` says
what to ask first (`own_answers`). So a plan with nothing new for the rules asks nothing.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRange
from jess.commands.planning.result import Refusal, RefusedError, UnansweredRule, WhyRefused
from jess.commands.scheduling import spans
from jess.commands.scheduling.inheritance import Placed
from jess.commands.scheduling.kinds import OwnWordsRule
from jess.commands.scheduling.scope import ScopeView
from jess.commands.scheduling.windows import WindowView
from jess.commands.series.rules import comes_at
from jess.db.calendar_models import CalendarEventRow
from jess.db.item_models import Item
from jess.db.models import ItemPerson, Person, Space
from jess.db.scheduling_models import RuleAnswer
from jess.library.planning import Event, Task, Time, Times, Window
from jess.library.ruling import contract
from jess.solver.types import Outside, Rule, Span, Strength, Within

_DAY = timedelta(days=1)


@dataclass(frozen=True)
class OwnRule:
    """One of them, as it is asked: the tasks it applies to, by their ids."""

    id: UUID
    said: OwnWordsRule
    strength: Strength
    tasks: frozenset[UUID]


@dataclass(frozen=True)
class Asked:
    """A rule to ask, and about what."""

    rule: OwnRule
    # What it is given but the task, as JSON; and the digest of that with the rule's version
    week: dict[str, Any]
    digest: str
    # What is said of each task that has no answer yet, by its digest
    tasks: dict[str, dict[str, Any]]


class UnansweredError(RefusedError):
    """Nothing is planned until these are asked (`own_answers.answered`)."""

    def __init__(self, asked: Sequence[Asked]) -> None:
        rule = asked[0].rule
        unanswered = UnansweredRule(rule_id=rule.id, words=rule.said.words)
        super().__init__(Refusal(why=WhyRefused.RULE_UNANSWERED, rule=unanswered))
        self.asked = tuple(asked)


@dataclass(frozen=True)
class Given:
    """The days a rule is asked about, and what is on them."""

    days: tuple[date, ...]
    zone: ZoneInfo
    windows: Mapping[str, tuple[spans.Span, ...]]
    busy: Sequence[BusyRange]
    titles: Mapping[UUID, str]
    tasks: Mapping[UUID, Task]

    @property
    def within(self) -> spans.Span:
        return spans.Span(comes_at(self.days[0], None, self.zone), comes_at(self.days[-1] + _DAY, None, self.zone))

    def week(self) -> dict[str, Any]:
        """All of it but the task, the same for the same days whenever it is asked."""
        within = (self.within,)
        windows = [
            Window(name=name, hours=[_local(each, self.zone) for each in spans.meeting(hours, within)])
            for name, hours in sorted(self.windows.items())
        ]
        events = [
            Event(
                **dict(_local(spans.Span(each.starts_at, each.ends_at), self.zone)),
                title=next((self.titles[one] for one in each.event_ids if one in self.titles), ""),
                away=each.out_of_office,
            )
            for each in self.busy
            if each.starts_at < self.within.ends_at and each.ends_at > self.within.starts_at
        ]
        return {
            "days": [day.isoformat() for day in self.days],
            "windows": [each.model_dump(mode="json") for each in windows],
            "events": sorted((each.model_dump(mode="json") for each in events), key=json.dumps),
        }


def _local(span: spans.Span, zone: ZoneInfo) -> Time:
    starts, ends = (each.astimezone(zone).replace(tzinfo=None, fold=0) for each in span)
    # An hour that comes twice may end before it starts, by the clock
    return Time(starts=starts, ends=max(ends, starts + timedelta(minutes=1)))


def hours_of(
    windows: Iterable[WindowView], days: tuple[date, ...], zone: ZoneInfo
) -> dict[str, tuple[spans.Span, ...]]:
    within = spans.Span(comes_at(days[0], None, zone), comes_at(days[-1] + _DAY, None, zone))
    return {
        each.name: spans.spans_of(each.hours.on, ZoneInfo(each.time_zone) if each.time_zone else zone, within)
        for each in windows
    }


async def read_given(  # noqa: PLR0913, PLR0917 - what a rule may ask about
    session: AsyncSession,
    days: tuple[date, ...],
    zone: ZoneInfo,
    windows: Iterable[WindowView],
    busy: Sequence[BusyRange],
    items: Collection[Placed],
) -> Given:
    row = CalendarEventRow
    ids = {one for each in busy for one in each.event_ids}
    titles = {each.id: each.title for each in await session.execute(select(row.id, row.title).where(row.id.in_(ids)))}
    return Given(days, zone, hours_of(windows, days, zone), busy, titles, await _tasks(session, items))


async def _tasks(session: AsyncSession, items: Collection[Placed]) -> dict[UUID, Task]:
    ids = {each.id for each in items}
    above = {one for each in items for one in each.above}
    rows = {each.id: each for each in (await session.execute(select(Item).where(Item.id.in_(ids | above)))).scalars()}
    spaces = {each.id: each.name for each in await session.execute(select(Space.id, Space.name))}
    people: dict[UUID, list[str]] = defaultdict(list)
    linked = select(ItemPerson.item_id, Person.name).join(Person, Person.id == ItemPerson.person_id)
    for item_id, name in await session.execute(linked.where(ItemPerson.item_id.in_(ids)).order_by(Person.name)):
        people[item_id].append(name)
    found = {}
    for each in items:
        row = rows.get(each.id)
        found[each.id] = Task(
            title=row.title if row else "",
            mode=each.mode.value if each.mode else None,
            space=spaces.get(each.space_id, ""),
            projects=[rows[one].title for one in each.above if one in rows],
            # A meeting that isn't agreed yet is no item
            people=people[each.id] if row else [one.name for one in each.people],
            minutes=row.estimate_min if row else None,
            due=row.due if row else None,
            priority=row.priority if row else None,
            splittable=bool(row and row.splittable),
        )
    return found


async def answers_to(session: AsyncSession, given: Given, rules: Sequence[OwnRule]) -> dict[UUID, dict[UUID, Times]]:
    """What each rule says of each of its tasks. `UnansweredError` when one wasn't asked yet."""
    if not rules:
        return {}
    week = given.week()
    said = {task_id: each.model_dump(mode="json") for task_id, each in given.tasks.items()}
    names = {task_id: _digest(each) for task_id, each in said.items()}
    digests = {rule.id: _digest([contract().decode(), rule.said.version, week]) for rule in rules}
    query = select(RuleAnswer.digest, RuleAnswer.answers).where(RuleAnswer.digest.in_(digests.values()))
    known: dict[str, dict[str, Any]] = {row.digest: row.answers for row in await session.execute(query)}
    missing, found = list[Asked](), dict[UUID, dict[UUID, Times]]()
    for rule in rules:
        there = known.get(digests[rule.id], {})
        tasks = rule.tasks & given.tasks.keys()
        if left := {names[each]: said[each] for each in sorted(tasks) if names[each] not in there}:
            missing.append(Asked(rule, week, digests[rule.id], left))
        else:
            found[rule.id] = {each: Times.model_validate(there[names[each]]) for each in tasks}
    if missing:
        raise UnansweredError(missing)
    return found


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def moments(times: Iterable[Time], days: Sequence[date], zone: ZoneInfo) -> tuple[spans.Span, ...]:
    """On the days planned alone: "from then on" may end in the year 9999, which no other time zone can say."""
    first, last = datetime.combine(days[0], time()), datetime.combine(days[-1] + _DAY, time())
    within = ((max(each.starts, first), min(each.ends, last)) for each in times)
    found = [
        spans.Span(comes_at(starts.date(), starts.time(), zone), comes_at(ends.date(), ends.time(), zone))
        for starts, ends in within
        if starts < ends
    ]
    # Empty when a clock change skips all of it
    return spans.merged(each for each in found if each.starts_at < each.ends_at)


@dataclass
class _Same:
    """The tasks a rule says the same of."""

    times: Times
    tasks: set[UUID] = field(default_factory=set)


def as_rules(rule: OwnRule, answers: Mapping[UUID, Times], days: Sequence[date], zone: ZoneInfo) -> Iterator[Rule]:
    """
    One rule of the solver for the times allowed and refused together, so one exception to it is enough.

    What it only penalises is a rule of its own, "when possible" whatever its strength.
    """
    groups: dict[str, _Same] = {}
    for task_id in sorted(answers):
        said = answers[task_id]
        groups.setdefault(said.model_dump_json(), _Same(said)).tasks.add(task_id)
    for name, same in sorted(groups.items()):
        tasks = frozenset(same.tasks)
        refused = moments(same.times.refused, days, zone)
        if same.times.allowed is not None:
            left = spans.without(moments(same.times.allowed, days, zone), refused)
            yield Within(id=uuid5(rule.id, f"holds-{name}"), strength=rule.strength, spans=_spans(left), tasks=tasks)
        elif refused:
            yield Outside(
                id=uuid5(rule.id, f"holds-{name}"), strength=rule.strength, spans=_spans(refused), tasks=tasks
            )
        if rather_not := moments(same.times.penalised, days, zone):
            made = uuid5(rule.id, f"rather-{name}")
            yield Outside(id=made, strength=Strength.WHEN_POSSIBLE, spans=_spans(rather_not), tasks=tasks)


def _spans(found: Iterable[spans.Span]) -> tuple[Span, ...]:
    return tuple(Span(starts_at=each.starts_at, ends_at=each.ends_at) for each in found)


def applies(scope: ScopeView, item: Placed) -> bool:
    if scope.space_id is not None:
        return item.space_id == scope.space_id
    if scope.item_id is not None:
        return scope.item_id in (item.id, *item.above)
    return scope.mode is None or item.mode == scope.mode
