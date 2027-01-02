"""What didn't fit and why, with the one exception that would make it fit, and the rules the plan relaxes."""

from dataclasses import replace
from uuid import UUID

from jess.solver.first_plan import Builder
from jess.solver.fitting import fitted
from jess.solver.grid import STEP_MINUTES, meeting, moment_of, without
from jess.solver.placing import free_starts, inside, kept_by
from jess.solver.problem import Problem, Unit, made_again, make_problem
from jess.solver.rules import applying, concerns, spared
from jess.solver.score import Broken, Starts, blocks_of, broken_limits, broken_rules, shared, used
from jess.solver.splitting import has_room, least_part, longest_part
from jess.solver.types import (
    BreakPerHour,
    Exempt,
    Gap,
    Limit,
    LongestTask,
    LongestWithoutBreak,
    NotPlaced,
    Outside,
    OverLimit,
    Relaxed,
    Rule,
    Strength,
    Task,
    WayOut,
    Week,
    WhyNot,
    Within,
)


def _legal(problem: Problem, starts: Starts) -> bool:
    return all(each.cost is not None for each in broken_rules(problem, starts))


def _holds_for(rule: Rule, unit: Unit) -> bool:
    """It gives way for urgent work only, which this isn't."""
    return isinstance(rule, Limit) and rule.only_for_urgent and not unit.rank.may_go_over


class Explainer:
    def __init__(self, week: Week, problem: Problem, starts: Starts) -> None:
        self._week, self._problem, self._starts = week, problem, starts
        self._tasks = {task.id: task for task in week.tasks}

    def not_placed(self) -> tuple[NotPlaced, ...]:
        """In the week's order."""
        units = {unit.task_id: unit for unit in self._problem.units}
        found = []
        for task in self._week.tasks:
            if task.id in self._problem.blocked:
                waits = self._problem.blocked[task.id]
                why = WhyNot.WAITS if waits else WhyNot.NO_LENGTH
                found.append(NotPlaced(task_id=task.id, minutes=task.minutes, why=why, waits_for=waits))
            elif (unit := units.get(task.id)) and (left := self._left(unit)):
                found.append(self._explain(task, unit, left))
        return tuple(found)

    def _left(self, unit: Unit) -> int:
        """The steps of it that aren't in the plan."""
        return sum(self._problem.parts[each].size for each in unit.parts if self._starts[each] is None)

    def _explain(self, task: Task, unit: Unit, left: int) -> NotPlaced:
        found = NotPlaced(task_id=task.id, minutes=left * STEP_MINUTES, why=WhyNot.FULL)
        units = self._problem.units
        if waits := frozenset(units[each].task_id for each in unit.after if self._left(units[each])):
            return found.model_copy(update={"why": WhyNot.WAITS, "waits_for": waits})
        steps = sum(self._problem.parts[each].size for each in unit.parts)
        # It may be cut as small as this
        least = least_part(steps, longest_part(self._week, task.id, steps)) if unit.splittable else steps
        period = (unit.earliest, max(unit.earliest, self._problem.hi))
        allowed = meeting(inside(task.allowed), (period,)) if period[0] < period[1] else ()
        if not has_room(allowed, steps, least):
            return found.model_copy(update={"why": WhyNot.NOT_ALLOWED})
        taken = self._problem.travel.widened(self._problem.taken, unit.index)
        if not has_room(without(allowed, taken), steps, least):
            return found.model_copy(update={"why": WhyNot.BUSY})
        found = found.model_copy(update={"way_out": self._way_out(task, unit)})
        if self._fits(self._week, self._problem, unit, alone=True) is None:
            return found.model_copy(update={"why": WhyNot.RULES, "rules": self._rules_against(task, unit, least)})
        return found

    def _fits(self, week: Week, problem: Problem, unit: Unit, *, alone: bool = False) -> int | None:
        """When the rest of it would start in this plan, or `alone` in the week, by the rules of this problem."""
        first, last = unit.parts[0], unit.parts[-1] + 1
        again = (*self._starts[:first], *([None] * len(unit.parts)), *self._starts[last:])
        if alone:
            before = {part for each in unit.after for part in problem.units[each].parts}
            again = tuple(start if index in before else None for index, start in enumerate(again))
        # The parts in the plan stay if they can. If not, all of it is placed again, and may be cut otherwise
        for starts in (again,) if alone or self._starts[first] is None else (self._starts, again):
            missing = next(each for each in unit.parts if starts[each] is None)
            builder = Builder(problem, starts)
            if builder.fill(unit) and (alone or _legal(problem, tuple(builder.starts))):
                return builder.starts[missing]
        if found := fitted(week, problem, again, unit):
            other, starts = found
            if None not in [starts[each] for each in other.units[unit.index].parts] and (alone or _legal(*found)):
                return starts[first]
        return None

    def _without(self, rule: Rule, task: Task, unit: Unit) -> tuple[Week, Problem]:
        """The week with your yes to this one exception, whether you may give it or not."""
        eased = rule.model_copy(update={"strength": Strength.ASK_FIRST})
        rules = tuple(eased if each is rule else each for each in self._week.rules)
        exceptions = self._week.exceptions.union([Exempt(rule_id=rule.id, task_id=task.id)])
        week = self._week.model_copy(update={"rules": rules, "exceptions": exceptions})
        return week, made_again(week, self._problem, unit)

    def _must_hold(self, task: Task, unit: Unit) -> list[Rule]:
        """The rules nothing lets this task break."""
        return [
            rule
            for rule in self._week.rules
            if concerns(self._week, rule, task.id)
            and (rule.strength is not Strength.WHEN_POSSIBLE or _holds_for(rule, unit))
            and not spared(self._week, rule, task.id)
        ]

    def _way_out(self, task: Task, unit: Unit) -> WayOut | None:
        """The firm rule to break for all that is left of it to fit, the rest of the plan as it is."""
        for rule in self._week.rules:
            if rule.strength is not Strength.ASK_FIRST or spared(self._week, rule, task.id):
                continue
            # A gap or a break of another task may keep this one away
            if concerns(self._week, rule, task.id) or isinstance(rule, Gap | LongestWithoutBreak | BreakPerHour):
                start = self._fits(*self._without(rule, task, unit), unit)
                if start is not None:
                    return WayOut(rule_id=rule.id, starts_at=moment_of(start))
        return None

    def _rules_against(self, task: Task, unit: Unit, size: int) -> tuple[UUID, ...]:
        """The rules any one of which is enough to keep it out, or else all of those that do together."""
        period = (self._problem.lo, self._problem.hi)
        free = free_starts(task, size, period, self._problem.taken)
        static = applying(self._week, task.id, Within, Outside, Gap, LongestTask)
        enough = [
            r.id for r, cost in static if cost is None and not meeting(free, kept_by(self._week, r, size, period))
        ]
        if enough:
            return tuple(enough)
        rules = self._must_hold(task, unit)
        needed = [r.id for r in rules if self._fits(*self._without(r, task, unit), unit, alone=True) is not None]
        return tuple(needed or [rule.id for rule in rules])

    def relaxed(self) -> tuple[Relaxed, ...]:
        """Each soft rule not kept, and each exception used, in order of time."""
        broken = {*broken_rules(self._problem, self._starts), *self._exceptions_used()}
        found = [
            Relaxed(
                rule_id=each.rule_id,
                task_ids=frozenset(self._problem.units[unit].task_id for unit in each.units),
                starts_at=moment_of(each.start),
                ends_at=moment_of(each.end),
            )
            for each in sorted(broken, key=lambda each: (each.start, each.end, each.rule_id, each.units))
        ]
        return tuple(found)

    def over_limit(self) -> tuple[OverLimit, ...]:
        """Each span the plan makes longer than a limit for urgent work only, in order of time."""
        blocks, found = blocks_of(self._problem, self._starts), []
        for limit in self._problem.limits:
            taken = used(limit, blocks)
            if limit.urgent is None or not limit.over(taken):
                continue
            over = limit.over(taken + limit.beyond)
            units = {each.unit for each in blocks if each.unit is not None and shared(each, limit.span)}
            found.append(
                OverLimit(
                    rule_id=limit.rule_id,
                    task_ids=frozenset(
                        self._problem.units[each].task_id for each in units & (limit.units - limit.ordinary)
                    ),
                    starts_at=moment_of(limit.span[0]),
                    ends_at=moment_of(limit.span[1]),
                    minutes=None if limit.tasks else over * STEP_MINUTES,
                    tasks=over if limit.tasks else None,
                )
            )
        return tuple(sorted(found, key=lambda each: (each.starts_at, each.ends_at, each.rule_id)))

    def _exceptions_used(self) -> list[Broken]:
        """What the limits would say, had you allowed none: an exempt task isn't counted by them."""
        if not self._week.exceptions:
            return []
        strict = make_problem(self._week.model_copy(update={"exceptions": frozenset()}))
        problem = replace(self._problem, limits=strict.limits)
        return [each for each in broken_limits(problem, blocks_of(problem, self._starts)) if each.cost is None]
