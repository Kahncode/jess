"""The spans a plan makes longer than a limit that gives way for urgent work only (D205), and for which work."""

from collections.abc import Iterable, Sequence
from uuid import UUID

from jess.solver.grid import STEP_MINUTES, moment_of, step_after, step_before
from jess.solver.importance import ranks_of
from jess.solver.limits import LimitSpan, limit_spans
from jess.solver.pauses import Work, pauses_of
from jess.solver.problem import break_share, period_of
from jess.solver.score import shared, used
from jess.solver.types import OverLimit, Week
from jess.solver.work import loads_of


def over_limits(week: Week) -> tuple[OverLimit, ...]:
    """Those of the current plan as it is: nothing is placed."""
    lo, hi = period_of(week)
    loads, _ = loads_of(week, lo)
    limits = limit_spans(week, loads, ranks_of(loads, lo, hi), break_share(pauses_of(week, loads)))
    index_of = {load.task.id: index for index, load in enumerate(loads)}
    blocks = [
        Work(step_before(each.starts_at), step_after(each.ends_at), index_of[each.task_id])
        for each in week.current
        if each.task_id in index_of
    ]
    return spans_over(limits, blocks, list(index_of))


def spans_over(limits: Iterable[LimitSpan], blocks: Sequence[Work], task_ids: Sequence[UUID]) -> tuple[OverLimit, ...]:
    """In order of time. `task_ids`: of each unit."""
    found = []
    for limit in limits:
        taken = used(limit, blocks)
        if limit.urgent is None or not limit.over(taken):
            continue
        over = limit.over(taken + limit.beyond)
        units = {each.unit for each in blocks if each.unit is not None and shared(each, limit.span)}
        found.append(
            OverLimit(
                rule_id=limit.rule_id,
                task_ids=frozenset(task_ids[each] for each in units & (limit.units - limit.ordinary)),
                starts_at=moment_of(limit.span[0]),
                ends_at=moment_of(limit.span[1]),
                minutes=None if limit.tasks else over * STEP_MINUTES,
                tasks=over if limit.tasks else None,
            )
        )
    return tuple(sorted(found, key=lambda each: (each.starts_at, each.ends_at, each.rule_id)))
