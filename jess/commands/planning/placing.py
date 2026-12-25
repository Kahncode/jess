"""One task placed at the time an exception was offered for, beside a plan that stays as it is."""

from datetime import datetime, timedelta
from uuid import UUID

from jess.commands.planning.gathering import without
from jess.commands.planning.result import Refusal, RefusedError, WhyRefused
from jess.commands.planning.rules import as_spans
from jess.commands.scheduling import spans
from jess.solver import Plan, Week, solve
from jess.solver.types import Task, Why


def place_there(week: Week, item_id: UUID, starts_at: datetime) -> Plan:
    """
    All that is left of the task, from that time on: in one go when it fits, in parts when it may be split.

    Everything else in the week is pinned, and every rule holds but the one you allowed. Raises `RefusedError` when the
    time isn't free any more.
    """
    task = next((each for each in week.tasks if each.id == item_id), None)
    if task is not None and task.minutes is not None:
        in_one = starts_at + timedelta(minutes=5 * -(-task.minutes // 5))
        for ends_at in (in_one, *((week.period.ends_at,) if task.splittable else ())):
            plan = solve(_only_from(week, task, starts_at, ends_at))
            mine = [each for each in plan.blocks if each.task_id == item_id and each.why is not Why.PINNED]
            left_out = any(each.task_id == item_id for each in plan.not_placed)
            if mine and not left_out and mine[0].starts_at == starts_at:
                return plan
    raise RefusedError(Refusal(why=WhyRefused.NO_LONGER_FREE))


def _only_from(week: Week, task: Task, starts_at: datetime, ends_at: datetime) -> Week:
    allowed = tuple(spans.Span(each.starts_at, each.ends_at) for each in task.allowed)
    outside = (
        spans.Span(week.period.starts_at, max(starts_at, week.period.starts_at + timedelta(microseconds=1))),
        spans.Span(ends_at, max(week.period.ends_at, ends_at + timedelta(microseconds=1))),
    )
    here = task.model_copy(update={"allowed": as_spans(without(allowed, outside))})
    return week.model_copy(update={"tasks": tuple(here if each.id == task.id else each for each in week.tasks)})
