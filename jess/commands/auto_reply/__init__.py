"""
Gmail's automatic reply while you are away (features §7b, D207). Gmail sends it: Jess only asks, then sets it.

- `opening`: an account's reply, for what reads or changes it. `away`: the time off it is for.
- `effects`: turning it on and off, each with a card, whatever your rules say. `saying`: the card's words.
- `writing`: its text, in your language and the way you write.
- `recording`: what was changed, and its undo.
- `following`: the card when the time off moves or ends.
"""

from jess.commands.auto_reply import effects, following, recording

__all__ = ["effects", "following", "recording"]
