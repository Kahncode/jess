"""
The solver (features §7, tech §3.6): places tasks in time.

A pure function: what it needs is in `Week`, what it found in `Plan`, and it reads no database and no calendar.

- `types`: what goes in and what comes out.
- `grid`: moments as 5-minute steps, and ranges of them.
- `problem`: the week made ready: which work matters most, its parts, and where each rule lets each part start.
- `limits`, `pauses`: the rules that depend on the rest of the plan: limits and gaps, and breaks.
- `score`: how good a plan is, level by level.
- `first_plan`: a plan at once, one task after the other, the most important first.
- `model`, `improve`: CP-SAT, from that plan, one level of importance after the other.
- `fitting`: a split task cut again to the time a plan leaves it.
- `over`: the days longer than a limit for urgent work only, in a new plan or in the current one.
- `explain`: what didn't fit and why, and the rules relaxed.
"""

from jess.solver.solve import solve
from jess.solver.types import Plan, Week

__all__ = ["Plan", "Week", "solve"]
