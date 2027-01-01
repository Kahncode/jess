"""
Work Jess offers on the user's tasks, and what it learns it may take (features §9, tech §2.6; D195, D196).

- `states`: which tasks work may be offered on, and the state each was looked at in.
- `looking`: the worker's pass, which has a new state looked at once.
- `look_run`: the run that looks, with one typed answer of the cheap model.
- `kinds`: the kinds of work, what you allow of each, and the count of your answers.
- `offering`: what code makes of that answer: a card, or the work itself.
- `answering`: the offer's card, and your answer to it.
- `asking_less`: the card that offers to stop asking for a kind.
"""

from jess.commands.work_offers import answering, asking_less, kinds, look_run, looking, offering, states

__all__ = ["answering", "asking_less", "kinds", "look_run", "looking", "offering", "states"]
