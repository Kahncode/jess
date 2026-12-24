"""
When things may happen (features §7; tech §3.6, §3.10): windows, opening hours, rules, and what they give for an item.

- `spans`: the time math, pure: hours as moments, over clock changes, and where they meet.
- `hours`: the hours of a week with exceptions on dates, checked and stored, of a window or of whoever is reached.
- `windows`, `opening`: your named windows, and the opening hours of a place or a mode of work.
- `kinds`, `scope`, `rules`: the kinds of rule with their parameters, what one applies to, and the rules themselves.
- `item_hours`: when an item can happen, set in one go from its page: its windows, days and weekly maximum.
- `starting`: the windows and rules a new instance starts from, rows like yours.
- `inheritance`, `can_happen`: which windows an item gets, and when it can happen. The solver and the screens read it
  from `can_happen.when_it_can_happen` alone.
"""

from jess.commands.scheduling import can_happen, item_hours, opening, rules, starting, windows

__all__ = ["can_happen", "item_hours", "opening", "rules", "starting", "windows"]
