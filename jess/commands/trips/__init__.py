"""
Your trips (features §7b, tech §3.10): found in your calendars or said in a chat, and yours only once you said yes.

- `commands`: adds, changes and removes one. `cards` and `device` ask you.
- `travels`: what the events of a trip say of it. Pure.
- `finding`, `look_run` and `routine`: trips found in your calendars.
- `following`: a trip whose flights move, after each sync.
- `moving`: what follows your time zone, moved when it changes. The zone itself is `jess.commands.zones`.
"""

from jess.commands.trips import cards, commands, device, following, look_run, moving, routine

__all__ = ["cards", "commands", "device", "following", "look_run", "moving", "routine"]
