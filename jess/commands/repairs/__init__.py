"""
Scripts that break, mended by Jess, and the work they were doing gone on with (tech §4.6, D171).

- `trouble`: what broke, in words of code, and how the run that mends it is told. `mending`: that run, in 3 tries.
- `kept`: what became of each. `cards`: the one card once the tries are over, about the task and never the code.
- `rules`: a planning rule in your own words, whose replan waits. A script a run started: `jess.tools.scripts_mending`.

Nothing here is started by a repair, so none leads to another. As built: docs/as-built/learning.md.
"""

from jess.commands.repairs import cards, rules

__all__ = ["cards", "rules"]
