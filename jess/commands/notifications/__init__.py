"""
What may interrupt you (tech §3.12): five kinds, through one gate, once each, with a reason you can read.

- `candidates`: made from the cards of the Inbox and your check-ins, never asked for by other code; `together`: from the
  time of a task you do together. `settling`: what is held and no longer so.
- `gate`: pure: whether one goes out now, waits or never does; `moments` reads what decides, `quiet` your quiet hours.
- `passing`: the job that takes what is held through the gate; `out` sends what it let through, as one; `words` says it.
- `less`: "Less of this". `read`: for Settings and Activity.
"""

from jess.commands.notifications import candidates, less, passing, together

__all__ = ["candidates", "less", "passing", "together"]
