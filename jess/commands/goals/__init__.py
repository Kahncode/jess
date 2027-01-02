"""
Goals and their numbers (features §3, D204).

- `standing`: how a goal goes, beside a straight line from its start to its date.
- `work`: the work done for one, by all that serves it or is under it.
- `measuring`, `readings`: its measure and its values, as commands.
- `views`: every goal with its number.
- `looking`: the run that reads a number by a script, from a page or a connected service.
- `proposing`, `cards`: how to measure a goal you add, asked on a card.
"""

from jess.commands.goals import cards, looking, measuring, proposing, readings, standing, views, work

__all__ = ["cards", "looking", "measuring", "proposing", "readings", "standing", "views", "work"]
