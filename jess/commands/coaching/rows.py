"""The coaching's rows, from what the nights kept of your days and from your goals, and the part that shows them."""

from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.coaching.coach_run import queue_coaching
from jess.commands.coaching.seen import (
    MONTH,
    WEEK,
    Fact,
    cases_of,
    overtime,
    planned_and_done,
    slips_most,
    takes_longer,
)
from jess.commands.coaching.trying import Try
from jess.commands.goals.views import GoalNumber, read_all
from jess.commands.injection.origins import outside_items
from jess.commands.items.common import ItemRef
from jess.commands.objectives.views import read_week
from jess.commands.pace.learning import days_left_out, finished_since
from jess.commands.pace.limits import break_share, daily_limit
from jess.commands.reviews.next_week import steps_towards
from jess.commands.reviews.weeks import nearest_week
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.scheduling.kinds import LimitDayRule, Strength
from jess.commands.scheduling.rules import RuleView, list_rules
from jess.db.item_models import Item
from jess.db.pace_models import DayTime

NAME = "coaching"
_GOALS = 2


async def read_facts(session: AsyncSession, now: datetime, week: date) -> list[Fact]:
    """`week`: the one to try something in, by its first day."""
    today = now.astimezone(await zone_or_utc(session)).date()
    first = today - MONTH
    left_out = await days_left_out(session, first, today)
    kept = select(DayTime).where(DayTime.day >= first, DayTime.day < today, DayTime.day.not_in(left_out))
    times = list(await session.scalars(kept.order_by(DayTime.day, DayTime.id)))
    lately = [each for each in times if each.day >= today - WEEK]
    rules = await list_rules(session)
    limit = daily_limit(rules)
    firm = daily_limit([each for each in rules if each.strength is not Strength.WHEN_POSSIBLE])
    soft = limit is not None and (firm is None or firm > limit)
    facts = [
        *planned_and_done(cases_of(lately)),
        *overtime(lately, limit, break_share(rules), week, is_soft=soft),
        *await _longer(session, first, left_out),
        *slips_most(cases_of(times), week),
        *await _goals_behind(session, now, today, week),
    ]
    return [Fact(each.row, None if each.trial and _is_there(each.trial, rules) else each.trial) for each in facts]


async def _longer(session: AsyncSession, first: date, left_out: set[date]) -> list[Fact]:
    finished = [each for each in await finished_since(session, first) if each.day not in left_out]
    ids = {each.project_id for each in finished if each.project_id}
    titles = {row.id: row.title for row in await session.execute(select(Item.id, Item.title).where(Item.id.in_(ids)))}
    return takes_longer(finished, titles, await outside_items(session, ids))


def _is_there(trial: Try, rules: Sequence[RuleView]) -> bool:
    """You said yes to one for these days of that week already, or set one yourself."""
    if trial.rule is None:
        return False
    wanted, scope = trial.rule.parameters, trial.rule.applies_to
    return any(
        isinstance(each.parameters, LimitDayRule)
        and isinstance(wanted, LimitDayRule)
        and (each.parameters.week, each.parameters.days) == (wanted.week, wanted.days)
        and (each.applies_to.space_id, each.applies_to.item_id, each.applies_to.mode) == (None, None, scope.mode)
        for each in rules
    )


async def _goals_behind(session: AsyncSession, now: datetime, today: date, week: date) -> list[Fact]:
    """The first to be reached first. One that began this week says nothing yet."""
    goals = await read_all(session, now)
    behind = [goals.number(each) for each in goals.behind()]
    behind = [each for each in behind if each.starts_on <= today - WEEK and None not in (each.value, each.should_be)]
    if not behind:
        return []
    chosen = {each.item.id for each in (await read_week(session, week)).objectives}
    steps = {each.id: next(iter(steps_towards(goals, each.id)), None) for each in behind[:_GOALS]}
    outside = await outside_items(session, [*steps, *(each for each in steps.values() if each)])
    found = []
    for each in behind[:_GOALS]:
        step, trial = steps[each.id], None
        if step is not None and not chosen & set(goals.served.tree.line(step)):
            item = ItemRef(id=step, title=goals.served.tree.rows[step].title)
            trial = Try(week, item=item, untrusted=step in outside)
        untrusted = each.id in outside or (each.measure is not None and each.measure.untrusted)
        found.append(Fact(_goal_row(each, untrusted=untrusted), trial))
    return found


def _goal_row(goal: GoalNumber, *, untrusted: bool) -> PartRow:
    unit = "%" if goal.measure is None else f" {goal.measure.unit}" if goal.measure.unit else ""
    said = f"{goal.title}: at {_number(goal.value)}{unit}, and {_number(goal.should_be)}{unit} would be on track"
    link = RowLink(to="item", id=str(goal.id))
    return PartRow(text=said, untrusted=untrusted, due=goal.ends_on, link=link)


def _number(value: float | None) -> str:
    return f"{value or 0:.1f}".removesuffix(".0")


async def _rows(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    return [each.row for each in await read_facts(session, now, await nearest_week(session, now))]


register_part(
    PartKind(
        NAME,
        "Coaching",
        NoSettings,
        _rows,
        "What your week shows, in numbers, and one thing to try",
        worded_by=queue_coaching,
    )
)
