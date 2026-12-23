"""
Repeating series and their occurrences (features §3, tech §3.2, §3.10): the time math, the engine and the commands.

Ticking a repeating item finishes its oldest open occurrence (`jess.commands.items.lifecycle`); the item stays.
"""

from jess.commands.series import commands, occurrences

__all__ = ["commands", "occurrences"]
