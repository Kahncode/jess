"""
Research before a task's time (features §11, tech §5.4): what a task needs found out is on it when its day starts.

- `choosing`: the tasks of a day to look at, and those a spending limit keeps from it.
- `routine`: the nightly routine, one run for each task. The run is `jess.agents.task_research`.
"""

from jess.commands.research import choosing, routine

__all__ = ["choosing", "routine"]
