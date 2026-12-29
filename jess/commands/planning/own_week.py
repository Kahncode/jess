"""A week of yours with what a rule in your own words would change in it, for the card that asks for your yes."""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.own_rule import BlockShown, EventShown, RuledDay, RuledOut
from jess.commands.items.common import Mode, get_item
from jess.commands.planning.gathering import Horizon
from jess.commands.planning.own_answers import answered
from jess.commands.planning.own_words import Given, OwnRule, answers_to, applies, moments, read_given
from jess.commands.planning.taken import taken_time
from jess.commands.scheduling import spans
from jess.commands.scheduling.inheritance import Placed, read_placed
from jess.commands.scheduling.kinds import OwnWordsRule
from jess.commands.scheduling.scope import ScopeView
from jess.commands.scheduling.windows import list_windows
from jess.commands.series.rules import comes_at
from jess.db.models import Item, Space
from jess.db.planning_models import PlannedBlock
from jess.jobs import Work
from jess.library.planning import Task, Time, Times
from jess.solver.types import Strength

_WEEK, _DAY = 7, timedelta(days=1)


@dataclass(frozen=True)
class _Planned:
    item_id: UUID
    title: str
    at: spans.Span


@dataclass(frozen=True)
class _Seen:
    given: Given
    planned: Sequence[_Planned]
    # What it says of a task of each mode, made up, so a week with nothing planned shows it too
    by_mode: dict[Mode | None, Times]
    by_task: dict[UUID, Times]

    def day(self, day: date) -> RuledDay:
        zone = self.given.zone
        within = spans.Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone))
        events = [
            EventShown(starts_at=each.starts_at, ends_at=each.ends_at, title=self._title(each.event_ids))
            for each in self.given.busy
            if each.starts_at < within.ends_at and each.ends_at > within.starts_at
        ]
        planned = [
            BlockShown(
                starts_at=each.at.starts_at, ends_at=each.at.ends_at, title=each.title, against=self._not_at(each)
            )
            for each in self.planned
            if within.starts_at <= each.at.starts_at < within.ends_at
        ]
        ruled_out = sorted(self._ruled_out(within), key=lambda each: (each.starts_at, each.rather_not, each.modes))
        return RuledDay(day=day, events=events, planned=planned, ruled_out=ruled_out)

    def _title(self, event_ids: Iterable[UUID]) -> str:
        return next((self.given.titles[each] for each in event_ids if each in self.given.titles), "")

    def _not_at(self, block: _Planned) -> bool:
        said = self.by_task.get(block.item_id)
        return said is not None and bool(spans.meeting((block.at,), self._never(said, block.at)))

    def _never(self, said: Times, within: spans.Span) -> tuple[spans.Span, ...]:
        refused = self._moments(said.refused)
        beyond = () if said.allowed is None else spans.without((within,), self._moments(said.allowed))
        return spans.meeting(spans.merged([*refused, *beyond]), (within,))

    def _moments(self, times: Iterable[Time]) -> tuple[spans.Span, ...]:
        return moments(times, self.given.days, self.given.zone)

    def _ruled_out(self, within: spans.Span) -> Iterator[RuledOut]:
        """What it says of every mode alike is said once, without them."""
        for rather_not in (False, True):
            modes: dict[tuple[spans.Span, ...], list[Mode | None]] = {}
            for mode, said in self.by_mode.items():
                found = (
                    spans.meeting(self._moments(said.penalised), (within,)) if rather_not else self._never(said, within)
                )
                modes.setdefault(found, []).append(mode)
            for found, those in modes.items():
                alike = len(those) == len(self.by_mode)
                names = [] if alike else [each.value for each in those if each]
                for each in found if alike or names else ():
                    yield RuledOut(starts_at=each.starts_at, ends_at=each.ends_at, modes=names, rather_not=rather_not)


async def week_with(work: Work, said: OwnWordsRule, scope: ScopeView, now: datetime) -> list[RuledDay]:
    """
    Seven days from today, with your calendars as last synced. The rule runs for it, in the sandbox.

    `RefusedError` when it doesn't answer, or your calendars aren't known.
    """
    made_up = {mode: uuid7() for mode in ((scope.mode,) if scope.mode else (None, *Mode))}

    async def read() -> _Seen:
        async with work.transaction() as session:
            return await _read(session, said, scope, now, made_up)

    seen = await answered(work, read, for_chat=True)
    today = now.astimezone(seen.given.zone).date()
    return [seen.day(today + index * _DAY) for index in range(_WEEK)]


async def _read(
    session: AsyncSession, said: OwnWordsRule, scope: ScopeView, now: datetime, made_up: dict[Mode | None, UUID]
) -> _Seen:
    horizon = await Horizon.read(session, now)
    # Whole weeks, as in planning: the seven days may end in the next one
    horizon = replace(horizon, weeks=max(2, horizon.weeks))
    zone = horizon.zone
    busy = await taken_time(session, horizon.starts_at, horizon.ends_at)
    planned = await _planned(session, now, zone)
    items = await read_placed(session, {each.item_id for each in planned})
    given = await read_given(session, horizon.days, zone, await list_windows(session), busy, items)
    space_id, space = await _space(session, scope)
    above = (scope.item_id,) if scope.item_id else ()
    like = {item_id: Placed(item_id, space_id, mode, None, above) for mode, item_id in made_up.items()}
    names = [scope.name] if scope.item_id and scope.name else []
    tasks = {item_id: _made_up(each.mode, space, names) for item_id, each in like.items()}
    given = replace(given, tasks={**given.tasks, **tasks})
    about = frozenset(each.id for each in (*items, *like.values()) if applies(scope, each))
    rule = OwnRule(uuid7(), said, Strength.ASK_FIRST, about)
    answers = (await answers_to(session, given, [rule]))[rule.id]
    return _Seen(given, planned, {mode: answers[item_id] for mode, item_id in made_up.items()}, answers)


def _made_up(mode: Mode | None, space: str, projects: list[str]) -> Task:
    return Task(
        title="",
        mode=mode.value if mode else None,
        space=space,
        projects=projects,
        people=[],
        minutes=None,
        due=None,
        priority=None,
        splittable=False,
    )


async def _space(session: AsyncSession, scope: ScopeView) -> tuple[UUID, str]:
    """The one it is on, or else the first there is."""
    space_id = (await get_item(session, scope.item_id)).space_id if scope.item_id else scope.space_id
    query = select(Space.id, Space.name).order_by(Space.id).limit(1)
    row = (await session.execute(query if space_id is None else query.where(Space.id == space_id))).one()
    return row.id, row.name


async def _planned(session: AsyncSession, now: datetime, zone: ZoneInfo) -> list[_Planned]:
    today, row = now.astimezone(zone).date(), PlannedBlock
    first, end = comes_at(today, None, zone), comes_at(today + _WEEK * _DAY, None, zone)
    query = (
        select(row.item_id, Item.title, row.starts_at, row.ends_at)
        .join(Item, Item.id == row.item_id)
        .where(row.starts_at >= first, row.starts_at < end)
        .order_by(row.starts_at, row.id)
    )
    return [
        _Planned(each.item_id, each.title, spans.Span(each.starts_at, each.ends_at))
        for each in await session.execute(query)
    ]
