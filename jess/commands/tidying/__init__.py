"""
The brain kept in order each week (features §16, tech §6.2, D172): links mended and duplicates merged, never a line of yours.

- `written`: which pages only Jess wrote, from what each change set did to them.
- `looking`: which pages changed since the last time, and the groups of them that may need something. No model.
- `commands`: a merge and a mended link, which check themselves whose pages they touch, whatever a model says.
- `reading`: what a run reads of one group, and its typed answer. `tidying_run`: the run, which has code act on it.
- `routine`: each Sunday, one run for each group.

As built: docs/as-built/brain.md.
"""

from jess.commands.tidying import commands, routine, tidying_run

__all__ = ["commands", "routine", "tidying_run"]
