"""
What a run may only propose (D93): a change to your settings or your scheduling rules, as an approval you tap.

- `asking`: raises the card, once for each matter. `settings` and `rules`: the exact change each yes makes, with what
  was there when Jess asked: a card about something that changed since is refused, and nothing changes.
"""

from jess.commands.proposals import asking, rules, settings

__all__ = ["asking", "rules", "settings"]
