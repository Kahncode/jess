"""
What you never get to (features §11; tech §3.13, D158), found by code, as it is asked for.

- `commands`: where it is looked for, what you passed over and what you want left alone.
- `touches`: when each item was last planned, chosen, worked on or edited by you.
- `finding`: the query, the best candidate first.
- `preparing`: each week, the best candidates are looked at for work Jess could do.
- `leaving`: what is left for you then, as the steps of the task.
"""

from jess.commands.slow_burn import commands, finding, leaving, preparing, touches

__all__ = ["commands", "finding", "leaving", "preparing", "touches"]
