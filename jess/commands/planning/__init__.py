"""
The plan (features §7; tech §2.3, §3.6): replanning, moving a block, and the ways out of what didn't fit.

- `starting`: a run asked for, its job queued. `runs`: one at a time, each kept with its result, and the plan as read.
- `replanning`: the job, from the sync of the calendars to the write of the plan. `placing`: an exception's one task.
- `gathering`: everything a plan depends on, as the solver takes it, from `tasks`, `rules`, `lengths` and `blocks`.
- `writing`: the plan as changes, in one command. `feasibility`: the due dates at risk after the weeks planned.
- `reporting` and `result`: what a run tells you, or why it did nothing.
- `following`: what you changed in Google. `moving`: a block you move or unpin in Jess.
- `freeing`: what a finished or dropped task had planned. `ways_out`: a task moved to next week.

Only a run plans anything, and only you start one.
"""

from jess.commands.planning import following, freeing, moving, replanning, starting, ways_out, writing

__all__ = ["following", "freeing", "moving", "replanning", "starting", "ways_out", "writing"]
