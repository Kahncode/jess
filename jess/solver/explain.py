"""What didn't fit and why, with the one exception that would make it fit, and the rules the plan relaxes."""

from dataclasses import replace
from uuid import UUID

from jess.solver.first_plan import Builder
from jess.solver.grid import STEP_MINUTES, meeting, moment_of, starts_in
from jess.solver.limits import LimitSpan, TaskGap
from jess.solver.pauses import Pause
from jess.solver.placing import free_starts, inside, kept_by, legal_starts
from jess.solver.problem import Problem, Unit, make_problem
from jess.solver.rules import applying, concerns
from jess.solver.score import Broken, Starts, blocks_of, broken_rules, broken_together, works_with
from jess.solver.types import (
    Gap,
    LongestTask,
    NotPlaced,
    Outside,
    Relaxed,
    Rule,
    Strength,
    Task,
    WayOut,
    Week,
    WhyNot,
    Within,
)


def _exempting[E: (LimitSpan, TaskGap, Pause)](rules: tuple[E, ...], rule: Rule, unit: Unit) -> tuple[E, ...]:
    """The unit isn't counted by this rule any more."""
    return tuple(replace(each, units=each.units - {unit.index}) if each.rule_id == rule.id else each for each in rules)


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
        size = next(self._problem.parts[each].size for each in unit.parts if self._starts[each] is None)
        period = (unit.earliest, max(unit.earliest, self._problem.hi))
        if not starts_in(meeting(inside(task.allowed), (period,)) if period[0] < period[1] else (), size):
            return found.model_copy(update={"why": WhyNot.NOT_ALLOWED})
        if not free_starts(task, size, period, self._problem.taken):
            return found.model_copy(update={"why": WhyNot.BUSY})
        found = found.model_copy(update={"way_out": self._way_out(task, unit)})
        if self._fits(self._problem, unit, alone=True) is None:
            return found.model_copy(update={"why": WhyNot.RULES, "rules": self._rules_against(task, unit, size)})
        return found

    def _fits(self, problem: Problem, unit: Unit, *, alone: bool = False) -> int | None:
        """When the rest of it would start in this plan, or `alone` in the week, by the rules of this problem."""
        theirs = problem.units[unit.index]
        first, last = unit.parts[0], unit.parts[-1] + 1
        # All of it again, which may be split otherwise
        again = [*self._starts[:first], *([None] * len(theirs.parts)), *self._starts[last:]]
        tries = [again]
        if alone:
            before = {part for each in theirs.after for part in problem.units[each].parts}
            tries = [[start if index in before else None for index, start in enumerate(again)]]
        elif self._starts[first] is not None and self._sizes(problem, theirs) == self._sizes(self._problem, unit):
            # The parts in the plan stay if they can
            tries = [list(self._starts), again]
        for starts in tries:
            missing = next(each for each in theirs.parts if starts[each] is None)
            builder = Builder(problem, tuple(starts))
            if builder.fill(theirs):
                return builder.starts[missing]
        return None

    @staticmethod
    def _sizes(problem: Problem, unit: Unit) -> list[int]:
        return [problem.parts[each].size for each in unit.parts]

    def _without(self, rule: Rule, task: Task, unit: Unit) -> Problem:
        """The problem with this one rule not holding for the task."""
        if isinstance(rule, LongestTask):
            # It may be split otherwise, the other tasks not
            others = frozenset(self._tasks if rule.tasks is None else rule.tasks) - {task.id}
            eased = rule.model_copy(update={"tasks": others})
            rules = tuple(eased if each is rule else each for each in self._week.rules)
            return make_problem(self._week.model_copy(update={"rules": rules}))
        # Only where this task may start is read from it
        week = self._week.model_copy(update={"rules": tuple(each for each in self._week.rules if each is not rule)})
        problem, period = self._problem, (self._problem.lo, self._problem.hi)
        parts = list(problem.parts)
        for index in unit.parts:
            starts, soft = legal_starts(week, task, parts[index].size, period, problem.taken)
            parts[index] = replace(parts[index], starts=starts, soft=soft)
        return replace(
            problem,
            parts=tuple(parts),
            limits=_exempting(problem.limits, rule, unit),
            gaps=_exempting(problem.gaps, rule, unit),
            pauses=_exempting(problem.pauses, rule, unit),
        )

    def _must_hold(self, task: Task) -> list[Rule]:
        """The rules nothing lets this task break."""
        given = {each.rule_id for each in self._week.exceptions if each.task_id == task.id}
        return [
            rule
            for rule in self._week.rules
            if concerns(self._week, rule, task.id)
            and rule.strength is not Strength.WHEN_POSSIBLE
            and not (rule.strength is Strength.ASK_FIRST and rule.id in given)
        ]

    def _way_out(self, task: Task, unit: Unit) -> WayOut | None:
        """The firm rule to break for all that is left of it to fit, the rest of the plan as it is."""
        for rule in self._must_hold(task):
            if rule.strength is Strength.ASK_FIRST:
                start = self._fits(self._without(rule, task, unit), unit)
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
        rules = self._must_hold(task)
        needed = [r.id for r in rules if self._fits(self._without(r, task, unit), unit, alone=True) is not None]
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

    def _exceptions_used(self) -> list[Broken]:
        """What the rules on several tasks would say, had you allowed none: an exempt task isn't counted by them."""
        if not self._week.exceptions:
            return []
        strict = make_problem(self._week.model_copy(update={"exceptions": frozenset()}))
        problem = replace(self._problem, limits=strict.limits, gaps=strict.gaps, pauses=strict.pauses)
        blocks = blocks_of(problem, self._starts)
        return [each for each in broken_together(problem, blocks, works_with(problem, blocks)) if each.cost is None]
