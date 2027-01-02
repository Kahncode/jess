"""
When you are off, by space (features §7b; tech §3.11): an event in your calendar says it, and nothing is planned there.

- `rows`: each period, tied to its event, and the command that adds one. `rules`: the shape of what may still happen.
- `following`: the periods follow their events, in each sync. `off`: when each space is off, and why.
- `holidays`: the public holidays that count as days off work.
"""

from jess.commands.time_off import following, rows

__all__ = ["following", "rows"]
