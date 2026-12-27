"""
Your own events, changed as effects (features §9, tech §5.1, D119): at once, or on a card, as `jess.commands.effects` decides.

- `actions`: create, move, change and cancel, each with a twin for an event with guests, which Google emails.
- `inviting`: create one with guests, add guests and remove them.
- `event`: what they share.
- `finding`: which event of the calendars' copy is meant, and the times a whole series moves to.
- `making`: the write itself, once, and what is recorded of it.
- `recording`: the row a change leaves in Jess, whose undo puts the event back.
- `saying`: the card's words.
"""

from jess.commands.own_events import actions, event, finding, inviting, making, recording, saying

__all__ = ["actions", "event", "finding", "inviting", "making", "recording", "saying"]
