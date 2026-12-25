"""The solver's one function."""

from itertools import combinations

from jess.solver.explain import Explainer
from jess.solver.grid import moment_of, step_after, step_before
from jess.solver.improve import best_plan
from jess.solver.problem import Problem, make_problem
from jess.solver.score import Starts, blocks_of
from jess.solver.types import Block, Collision, Plan, Week, Why


def solve(week: Week) -> Plan:
    """
    The best plan of the week found in about 5 seconds. The same week gives the same plan.

    CPU-bound and synchronous: async code calls it in a thread.
    """
    problem = make_problem(week)
    starts = best_plan(problem)
    explainer = Explainer(week, problem, starts)
    return Plan(
        blocks=_blocks(week, problem, starts),
        not_placed=explainer.not_placed(),
        relaxed=explainer.relaxed(),
        collisions=_collisions(week),
    )


def _blocks(week: Week, problem: Problem, starts: Starts) -> tuple[Block, ...]:
    dues = {task.id: task.due for task in week.tasks}
    joined: list[tuple[int, int, int]] = []
    for work in blocks_of(problem, starts):
        if work.unit is None:
            continue
        if joined and joined[-1][0] == work.unit and joined[-1][2] == work.start:
            joined[-1] = (work.unit, joined[-1][1], work.end)
        else:
            joined.append((work.unit, work.start, work.end))
    current = {(each.task_id, step_before(each.starts_at), step_after(each.ends_at)) for each in week.current}
    found = [
        Block(
            task_id=(unit := problem.units[index]).task_id,
            starts_at=moment_of(start),
            ends_at=moment_of(end),
            why=unit.rank.why,
            kept=(unit.task_id, start, end) in current,
        )
        for index, start, end in joined
    ]
    found += [Block(**dict(each), why=Why.PINNED, kept=True) for each in week.pinned]
    late = [(due := dues.get(each.task_id)) is not None and each.ends_at > due for each in found]
    blocks = [each.model_copy(update={"late": is_late}) for each, is_late in zip(found, late, strict=True)]
    return tuple(sorted(blocks, key=lambda each: (each.starts_at, each.ends_at, each.task_id)))


def _collisions(week: Week) -> tuple[Collision, ...]:
    pairs = [(pinned, other) for pinned in week.pinned for other in week.busy]
    pairs += list(combinations(week.pinned, 2))
    return tuple(
        Collision(pinned=pinned, other=other)
        for pinned, other in pairs
        if pinned.starts_at < other.ends_at and other.starts_at < pinned.ends_at
    )
