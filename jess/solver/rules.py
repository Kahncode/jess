"""Which rules hold for a task, and what breaking one costs."""

from collections.abc import Iterator
from uuid import UUID

from jess.solver.types import Exempt, Rule, Strength, Week

# What one hour of a broken rule costs, in steps: a firm one you allowed an exception to is still the last to go
SOFT_COST, ALLOWED_COST = 12, 120


def cost_for(week: Week, rule: Rule, task_id: UUID) -> int | None:
    """None when the rule must hold for the task."""
    if rule.strength is Strength.WHEN_POSSIBLE:
        return SOFT_COST
    if rule.strength is Strength.ASK_FIRST and Exempt(rule_id=rule.id, task_id=task_id) in week.exceptions:
        return ALLOWED_COST
    return None


def in_scope(rule: Rule, task_id: UUID) -> bool:
    return rule.tasks is None or task_id in rule.tasks


def applying[R: Rule](week: Week, task_id: UUID, *kinds: type[R]) -> Iterator[tuple[R, int | None]]:
    """The rules of these kinds on the task, each with what breaking it costs."""
    for rule in week.rules:
        if isinstance(rule, kinds) and in_scope(rule, task_id):
            yield rule, cost_for(week, rule, task_id)


def counted(week: Week, rule: Rule, task_ids: list[UUID]) -> frozenset[int]:
    """The indexes of the tasks a rule on several counts: those it applies to, less those you exempted from it."""
    exempt = {each.task_id for each in week.exceptions if each.rule_id == rule.id}
    if rule.strength is not Strength.ASK_FIRST:
        exempt = set()
    return frozenset(i for i, each in enumerate(task_ids) if in_scope(rule, each) and each not in exempt)
