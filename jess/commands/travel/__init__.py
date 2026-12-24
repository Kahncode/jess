"""
Getting from one place to another (features §7; tech §3.7): how long it takes, and which way you would go.

- `rules`: how you get around, and the buffers, yours to change.
- `memory`: the answers of Google Maps, for a few minutes and in this process alone: its terms let none be stored.
- `times`: how long a trip takes by one mode, or that it isn't known, and why. Never a guess.
- `choosing`: the way you would go by your rules, with the reason.
"""

from jess.commands.travel import choosing, memory, rules, times

__all__ = ["choosing", "memory", "rules", "times"]
