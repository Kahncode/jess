"""What each day has left within a task's hours, for the card of one that doesn't fit (features §7). Pure, as `offers`."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from jess.commands.planning.beside import trips_beside
from jess.commands.planning.gathering import Gathered
from jess.commands.scheduling import spans
from jess.commands.series.rules import comes_at
from jess.solver.types import TaskBlock, Within

_DAY = timedelta(days=1)
# The days shown beside what doesn't fit
_MOST_DAYS = 7


class FreeDay(BaseModel):
    """Stored with its card: never rename a field."""

    model_config = ConfigDict(frozen=True)
    day: date
    # Free within its hours
    minutes: int
    away: bool


def free_days(gathered: Gathered, item_id: UUID, blocks: Sequence[TaskBlock], due_at: datetime) -> tuple[FreeDay, ...]:
    """What each day until its due date has left within its hours."""
    week, zone = gathered.week, gathered.horizon.zone
    task = next(each for each in week.tasks if each.id == item_id)
    free = tuple(spans.Span(each.starts_at, each.ends_at) for each in task.allowed)
    for rule in week.rules:
        if isinstance(rule, Within) and (rule.tasks is None or item_id in rule.tasks):
            free = spans.meeting(free, spans.merged(spans.Span(each.starts_at, each.ends_at) for each in rule.spans))
    taken = (*week.busy, *blocks, *trips_beside(gathered, blocks))
    free = spans.without(free, spans.merged(spans.Span(each.starts_at, each.ends_at) for each in taken))
    away = [spans.Span(each.starts_at, each.ends_at) for each in gathered.events if not each.is_meeting]
    away += gathered.off.get(item_id, ())
    found = []
    for day in list(spans.days_of(spans.Span(week.now, due_at - timedelta(microseconds=1)), zone))[:_MOST_DAYS]:
        whole = (spans.Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone)),)
        left = spans.meeting(spans.meeting(free, whole), (spans.Span(week.now, due_at),))
        minutes = sum(int((each.ends_at - each.starts_at).total_seconds()) // 60 for each in left)
        found.append(FreeDay(day=day, minutes=minutes, away=bool(spans.meeting(spans.merged(away), whole))))
    return tuple(found)
