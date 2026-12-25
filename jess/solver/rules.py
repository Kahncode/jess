"""Which rules hold for a task, and what breaking one costs."""

from collections.abc import Iterator
from uuid import UUID

from jess.solver.types import Exempt, Gap, Rule, Strength, TaskBlock, Week

# What one hour of a broken rule costs, in steps: a firm one you allowed an exception to is still the last to go
SOFT_COST, ALLOWED_COST = 12, 120


def spared(week: Week, rule: Rule, task_id: UUID) -> bool:
    """You allowed the exception to this firm rule for the task."""
    return rule.strength is Strength.ASK_FIRST and Exempt(rule_id=rule.id, task_id=task_id) in week.exceptions


def cost_for(week: Week, rule: Rule, task_id: UUID) -> int | None:
    """None when the rule must hold for the task."""
    if rule.strength is Strength.WHEN_POSSIBLE:
        return SOFT_COST
    return ALLOWED_COST if spared(week, rule, task_id) else None


def in_scope(rule: Rule, task_id: UUID) -> bool:
    return rule.tasks is None or task_id in rule.tasks


def pinned_before_gap(week: Week, rule: Gap, *, exempt: bool = False) -> list[TaskBlock]:
    """The pinned blocks a gap on tasks asks free time after, or those you `exempt`ed from it."""
    if rule.tasks is None:
        return []
    return [e for e in week.pinned if in_scope(rule, e.task_id) and spared(week, rule, e.task_id) is exempt]


def concerns(week: Week, rule: Rule, task_id: UUID) -> bool:
    """The rule applies to the task, or keeps every task away from a pinned block."""
    return in_scope(rule, task_id) or (isinstance(rule, Gap) and bool(pinned_before_gap(week, rule)))


def applying[R: Rule](week: Week, task_id: UUID, *kinds: type[R]) -> Iterator[tuple[R, int | None]]:
    """The rules of these kinds that concern the task, each with what breaking it costs."""
    for rule in week.rules:
        if isinstance(rule, kinds) and concerns(week, rule, task_id):
            yield rule, cost_for(week, rule, task_id)


def exempted(week: Week, rule: Rule, task_ids: list[UUID]) -> frozenset[int]:
    """
    The indexes of the tasks you allowed an exception to a rule between blocks, a gap or a break.

    One is enough for the blocks around it, so a task the rule doesn't apply to, but which it keeps away, may have one.
    """
    return frozenset(i for i, each in enumerate(task_ids) if spared(week, rule, each))


def covered(rule: Rule, task_ids: list[UUID]) -> frozenset[int]:
    """The indexes of the tasks a rule applies to, those you exempted from it included."""
    return frozenset(i for i, each in enumerate(task_ids) if in_scope(rule, each))


def counted(week: Week, rule: Rule, task_ids: list[UUID]) -> frozenset[int]:
    """The indexes of the tasks a rule on several counts: those it applies to, less those you exempted from it."""
    return frozenset(i for i, each in enumerate(task_ids) if in_scope(rule, each) and not spared(week, rule, each))
