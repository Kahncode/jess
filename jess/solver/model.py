"""
The parts of a problem as a CP-SAT model: some blocks of a week, around those that stay.

It reads the rules as `jess.solver.score` does, or a little more strictly where that keeps it small. That module judges
the plan.
"""

from collections.abc import Sequence
from typing import Any

from ortools.sat.python import cp_model

from jess.solver.grid import Range, Ranges, meeting, without
from jess.solver.importance import LATE_LEVEL, LEVELS
from jess.solver.limits import LimitSpan, TaskGap
from jess.solver.problem import Part, Problem
from jess.solver.score import early_weight

type Expression = Any


def within(ranges: Ranges) -> cp_model.Domain:
    return cp_model.Domain.from_intervals([[first, last - 1] for first, last in ranges])


class WeekModel:
    """`measures` are those of `Score`, in order, each with the most it can be."""

    def __init__(self, problem: Problem) -> None:
        self.problem = problem
        self.cp = cp_model.CpModel()
        self.placed: list[Expression] = []
        self.starts: list[Expression] = []
        self._touching: dict[tuple[Range, int], Expression] = {}
        self._broken: Expression = 0
        self._most_broken = 0
        self._place_parts()
        self._order_parts()
        self._keep_rules_on_each()
        for limit in problem.limits:
            self._keep_limit(limit)
        for gap in problem.gaps:
            self._keep_gap(gap)
        self._others = [*self._missing(), *self._early_and_kept()]

    @property
    def measures(self) -> list[tuple[Expression, int]]:
        *missing, waiting, moved, lateness = self._others
        return [*missing, (self._broken, self._most_broken), waiting, moved, lateness]

    def cost(self, broken: Expression, cost: int, most: int = 1) -> None:
        """What it costs, each time a rule is broken."""
        self._broken += broken * cost
        self._most_broken += most * cost

    def _place_parts(self) -> None:
        intervals = []
        for part in self.problem.parts:
            placed = self.cp.new_bool_var("")
            start = self.cp.new_int_var_from_domain(
                within(part.starts or ((self.problem.lo, self.problem.lo + 1),)), ""
            )
            if not part.starts:
                self.cp.add(placed == 0)
            self.placed.append(placed)
            self.starts.append(start)
            intervals.append(self.cp.new_optional_fixed_size_interval_var(start, part.size, placed, ""))
        self.cp.add_no_overlap(intervals)

    def _follows(self, part: Part, before: Part, between: int) -> None:
        self.cp.add_implication(self.placed[part.index], self.placed[before.index])
        after = self.starts[before.index] + before.size + between
        self.cp.add(self.starts[part.index] >= after).only_enforce_if(self.placed[part.index])

    def _order_parts(self) -> None:
        parts = self.problem.parts
        for unit in self.problem.units:
            if not unit.parts:
                continue
            first = unit.parts[0]
            for before, part in zip(unit.parts, unit.parts[1:], strict=False):
                self._follows(parts[part], parts[before], unit.between_parts)
            for each in unit.after:
                self._follows(parts[first], parts[self.problem.units[each].parts[-1]], 0)
            self.cp.add(self.starts[first] >= unit.earliest).only_enforce_if(self.placed[first])

    def _keep_rules_on_each(self) -> None:
        for part in self.problem.parts:
            placed, start = self.placed[part.index], self.starts[part.index]
            for rule in part.soft:
                kept = meeting(part.starts, rule.starts)
                if kept == part.starts:
                    continue
                broken = self.cp.new_bool_var("")
                self.cp.add_implication(broken, placed)
                if kept:
                    self.cp.add_linear_expression_in_domain(start, within(kept)).only_enforce_if(placed, ~broken)
                else:
                    self.cp.add_implication(placed, broken)
                self.cost(broken, rule.cost)

    def touching(self, part: Part, span: Range) -> Expression:
        """Whether the part is placed with a moment in the span; None when it never is."""
        if (span, part.index) not in self._touching:
            clear = without(part.starts, ((span[0] - part.size + 1, span[1]),))
            placed = self.placed[part.index]
            if clear == part.starts:
                found = None
            elif not clear:
                found = placed
            else:
                found = self.cp.new_bool_var("")
                self.cp.add_implication(found, placed)
                start = self.starts[part.index]
                self.cp.add_linear_expression_in_domain(start, within(clear)).only_enforce_if(placed, ~found)
            self._touching[span, part.index] = found
        return self._touching[span, part.index]

    def _keep_limit(self, limit: LimitSpan) -> None:
        used: list[Expression] = []
        for index in sorted(limit.units):
            parts = [self.problem.parts[each] for each in self.problem.units[index].parts]
            inside = [(part, self.touching(part, limit.span)) for part in parts]
            literals = [literal for _, literal in inside if literal is not None]
            if not limit.tasks:
                used += [literal * part.size * limit.scale for part, literal in inside if literal is not None]
            elif literals:
                used.append(self.any_of(literals))
        if not used:
            return
        over = 0
        if limit.cost is not None:
            most = sum(part.size for part in self.problem.parts) * limit.scale
            over = self.cp.new_int_var(0, most, "")
            self.cost(over, limit.cost, most)
        self.cp.add(sum(used) <= limit.room + over * limit.one)

    def _keep_gap(self, gap: TaskGap) -> None:
        intervals = [self.cp.new_fixed_size_interval_var(start, end - start, "") for start, end in self.problem.taken]
        for part in self.problem.parts:
            placed, start = self.placed[part.index], self.starts[part.index]
            free: Expression = gap.steps if part.unit in gap.units else 0
            if free and gap.cost is not None:
                broken = self.cp.new_bool_var("")
                self.cp.add_implication(broken, placed)
                self.cost(broken, gap.cost)
                free = gap.steps * ~broken
            end = self.cp.new_int_var(self.problem.lo, self.problem.hi + gap.steps, "")
            intervals.append(self.cp.new_optional_interval_var(start, part.size + free, end, placed, ""))
        self.cp.add_no_overlap(intervals)

    def _in_time(self, part: Part, due: int) -> Expression:
        in_time = self.cp.new_bool_var("")
        self.cp.add_implication(in_time, self.placed[part.index])
        self.cp.add(self.starts[part.index] + part.size <= due).only_enforce_if(in_time)
        return in_time

    def _missing(self) -> list[tuple[Expression, int]]:
        missing: list[Expression] = [0] * LEVELS
        most = [0] * LEVELS
        for part in self.problem.parts:
            rank, placed = self.problem.units[part.unit].rank, self.placed[part.index]
            if rank.can_be_late and rank.due is not None:
                missing[LATE_LEVEL] += part.worth * ~placed
                most[LATE_LEVEL] += part.worth
                placed = self._in_time(part, rank.due)
            missing[rank.level] += part.worth * ~placed
            most[rank.level] += part.worth
        return list(zip(missing, most, strict=True))

    def _early_and_kept(self) -> list[tuple[Expression, int]]:
        """How long the urgent work waits, the blocks moved, and how late all of it is."""
        waiting, moved, lateness = ((0, 0) for _ in range(3))
        for part in self.problem.parts:
            if part.starts:
                first, last = part.starts[0][0], part.starts[-1][1]
                weight = early_weight(self.problem, part)
                early = (self.starts[part.index] - first) * weight, (last - first) * weight
                lateness = lateness[0] + early[0], lateness[1] + early[1]
                if self.problem.units[part.unit].rank.urgent:
                    waiting = waiting[0] + early[0], waiting[1] + early[1]
            if part.current is not None:
                moved = moved[0] + self._moved(part, part.current), moved[1] + 1
        return [waiting, moved, lateness]

    def _moved(self, part: Part, current: int) -> Expression:
        moved = self.cp.new_bool_var("")
        if any(first <= current < last for first, last in part.starts):
            self.cp.add_implication(~moved, self.placed[part.index])
            self.cp.add(self.starts[part.index] == current).only_enforce_if(~moved)
        else:
            self.cp.add(moved == 1)
        return moved

    def in_ranges(self, part: Part, ranges: Ranges, literal: Expression) -> bool:
        """The part starts in the ranges if the literal holds. False when it never can."""
        found = meeting(part.starts, ranges)
        if found:
            domain = within(found)
            self.cp.add_linear_expression_in_domain(self.starts[part.index], domain).only_enforce_if(literal)
        return bool(found)

    def any_of(self, literals: Sequence[Expression]) -> Expression:
        found = self.cp.new_bool_var("")
        for literal in literals:
            self.cp.add_implication(literal, found)
        return found
