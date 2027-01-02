"""Your daily limit, where what gets done in a day starts and which it never goes over (tech §3.9)."""

from collections.abc import Sequence
from datetime import time

from jess.commands.scheduling.kinds import BreakPerHourRule, LimitDayRule, LongestWithoutBreakRule
from jess.commands.scheduling.rules import RuleView
from jess.commands.scheduling.scope import ScopeView

_MIDNIGHT = time()


def daily_limit(rules: Sequence[RuleView]) -> int | None:
    """The minutes of the strictest rule on every whole day and everything, its breaks and meetings included."""
    said = [each.parameters for each in rules if each.applies_to == ScopeView() and each.is_on]
    whole = [
        each.minutes
        for each in said
        if isinstance(each, LimitDayRule)
        and each.minutes is not None
        and each.always
        and (each.starts or _MIDNIGHT) == (each.ends or _MIDNIGHT) == _MIDNIGHT
    ]
    return min(whole, default=None)


def break_share(rules: Sequence[RuleView]) -> float:
    """The breaks each minute of work earns by the rules on everything, as the solver counts them in a limit."""
    shares = [0.0]
    for each in rules:
        if each.applies_to != ScopeView():
            continue
        if isinstance(each.parameters, BreakPerHourRule):
            shares.append(each.parameters.break_minutes / 60)
        elif isinstance(each.parameters, LongestWithoutBreakRule):
            shares.append(each.parameters.break_minutes / each.parameters.minutes)
    return max(shares)
