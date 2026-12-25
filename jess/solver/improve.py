"""
The best plan found in the time there is: CP-SAT plans two days again at a time, until nothing gets better.

Time is counted in CP-SAT's own deterministic measure, so the same week gives the same plan, whatever else the machine
does. The clock only stops a machine far slower than that expects.
"""

from time import monotonic

from ortools.sat.python import cp_model

from jess.solver.breaks_model import BreaksModel
from jess.solver.first_plan import Builder, first_plan, in_order
from jess.solver.fitting import fit_split_tasks
from jess.solver.grid import Range
from jess.solver.model import Expression, WeekModel
from jess.solver.neighbourhoods import Neighbourhood, days_of, windows
from jess.solver.problem import Problem
from jess.solver.score import Starts, score
from jess.solver.travel_model import TravelModel
from jess.solver.types import Week

_SECONDS = 4.5
# In deterministic time: for all, for one solve, and what building a model costs beside it
_WORK, _ONE_SOLVE, _BUILDING = 0.25, 0.01, 0.002
# So few parts are planned all at once first
_FEW, _ALL_AT_ONCE = 14, 0.1
# A larger objective would overflow
_LARGEST = 1 << 50


def _together(measures: list[tuple[Expression, int]]) -> list[Expression]:
    """The measures as few objectives, in order: in each, one step of a measure outweighs all of those after it."""
    objectives: list[Expression] = []
    scale = 1
    for measure, most in reversed(measures):
        if not most:
            continue
        if objectives and scale * (most + 1) <= _LARGEST:
            objectives[0] = objectives[0] + measure * scale
        else:
            objectives.insert(0, measure)
            scale = 1
        scale *= most + 1
    return objectives


class _Search:
    def __init__(self, problem: Problem, plan: Starts, deadline: float) -> None:
        self._problem = problem
        self.best, self._score = plan, score(problem, plan)
        self._work, self._deadline = _WORK, deadline

    @property
    def over(self) -> bool:
        return self._work <= 0 or monotonic() >= self._deadline

    def improve(self, window: tuple[Range, ...], turn: int, work: float = _ONE_SOLVE) -> bool:
        """Plan the window again. True when the plan is better."""
        around = Neighbourhood(self._problem, self.best, window, turn)
        if not around.indexes:
            return False
        model = WeekModel(around.problem)
        BreaksModel(model, window)
        TravelModel(model)
        self._work -= _BUILDING
        starts = around.current()
        for objective in _together(model.measures):
            for at, start, placed in zip(starts, model.starts, model.placed, strict=True):
                model.cp.add_hint(placed, at is not None)
                if at is not None:
                    model.cp.add_hint(start, at)
            solver = self._solve(model, objective, work)
            if solver is None:
                break
            pairs = zip(model.starts, model.placed, strict=True)
            starts = [solver.value(start) if solver.value(placed) else None for start, placed in pairs]
            model.cp.add(objective <= round(solver.objective_value))
            model.cp.clear_hints()
        return self._judge(around.put_back(starts))

    def _solve(self, model: WeekModel, objective: Expression, work: float) -> cp_model.CpSolver | None:
        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        solver.parameters.random_seed = 1
        # On models this small, both take longer than the search they save
        solver.parameters.cp_model_presolve = False
        solver.parameters.linearization_level = 0
        solver.parameters.max_deterministic_time = work
        solver.parameters.max_time_in_seconds = max(0.01, self._deadline - monotonic())
        model.cp.minimize(objective)
        status = solver.solve(model.cp)
        self._work -= solver.deterministic_time
        return solver if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None

    def _judge(self, plan: Starts) -> bool:
        """Keep the plan if it is better, with what still fits in it."""
        if None in plan:
            builder = Builder(self._problem, plan)
            for unit in in_order(self._problem):
                builder.fill(unit)
            plan = tuple(builder.starts)
        found = score(self._problem, plan)
        better = found < self._score
        if better:
            self.best, self._score = plan, found
        return better


def best_plan(week: Week, problem: Problem) -> tuple[Problem, Starts]:
    """With the problem it is a plan of: a split task may be cut otherwise than it was."""
    deadline = monotonic() + _SECONDS
    keeps = [True, False] if any(part.current is not None for part in problem.parts) else [False]
    plan = min((first_plan(problem, keeping=each) for each in keeps), key=lambda each: score(problem, each))
    problem, plan = fit_split_tasks(week, problem, plan, deadline)
    days = days_of(problem)
    if not days:
        return problem, plan
    search = _Search(problem, plan, deadline)
    if len(problem.parts) <= _FEW:
        search.improve(tuple(days), 0, _ALL_AT_ONCE)
    turn, better = 0, True
    while better and not search.over:
        better = False
        for window in windows(days):
            if not search.over:
                better = search.improve(window, turn) or better
        turn += 1
    return fit_split_tasks(week, problem, search.best, deadline)
