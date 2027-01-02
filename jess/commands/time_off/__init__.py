"""
When you are off, by space (features §7b; tech §3.11): an event in your calendar says it, and nothing is planned there.

- `rows`: each period, tied to its event, and the command that adds one. `rules`: the shape of what may still happen.
- `following`: the periods follow their events, in each sync. `off`: when each space is off, and why.
- `adding`: the event Jess writes when you ask for time off.
- `holidays`: the public holidays that count as days off work. `respecting`: what you said of them.
- `understanding`: your words, turned into those rules. `saying`: the rules in plain words. `fine`: the hours they open.
- `offering`: the rules Jess proposes by itself, from your words or the last time. `asks`: what may ask for your time off.
- `away`: what time off holds back, by its rules. `about`: the spaces a card or a row is about. `sending`: what asks
  first meanwhile.
- `candidates`: the ordinary events that may be time off. `looking`: what a model says of each. `found`: the card that asks.
"""

from jess.commands.time_off import adding, asks, following, found, looking, offering, respecting, rows, sending

__all__ = ["adding", "asks", "following", "found", "looking", "offering", "respecting", "rows", "sending"]
