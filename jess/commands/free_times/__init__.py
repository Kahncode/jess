"""
Free times to offer for a meeting (features §14): three of them, by code alone, for the words of a reply.

- `gathering`: all that is taken, and the rules and hours that hold for the meeting, as the solver takes them.
- `finding`: the three times, on the solver, one after the other.
- `offers`: what was offered to someone. It holds nothing: when one of them is taken before they answer, a card says so.
"""

from jess.commands.free_times import finding, gathering, offers

__all__ = ["finding", "gathering", "offers"]
