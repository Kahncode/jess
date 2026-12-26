"""
What Jess learns from what you keep, change and refuse (features §3, §4; tech §3.8), all of it counted by code.

- `lengths`: the usual length of a kind of work in a project, from the tasks already done.
- `answers`: what you did with each thing proposed from outside material.
- `trusting`: the card that offers to add a kind of them without asking, and whether you allowed it.
- `areas`: the areas none of your labels covers, and the card that suggests a label for one.
- `splitting`, `split_run`: a big task's steps, added under it, and the run in which a model writes them.
"""

from jess.commands.learning import answers, areas, lengths, split_run, splitting, trusting

__all__ = ["answers", "areas", "lengths", "split_run", "splitting", "trusting"]
