"""
Where items happen (features §3; tech §5.1): your places, your contacts' addresses, and Google Maps with your own key.

- `commands`: an item's place, set and stored in one change.
- `views`: a place as the app shows it, and the ones you used.
- `memory`: what Google Maps said of a place, for a few minutes (D103).
- `lookup`: what your contacts and Google Maps know, asked as you type and never stored.
- `maps_key`: the Google Maps key, as a secret to use and to bring back.
"""

from jess.commands.places import commands, lookup, maps_key, memory, views

__all__ = ["commands", "lookup", "maps_key", "memory", "views"]
