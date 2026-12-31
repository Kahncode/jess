"""
Watching a page of the web, or a read of a connected service, for you (tech §3.3): "Tell me when the ski pass goes on sale".

A script of the library says what matters in the text and whether it happened (`jess.library.watching`). Jess reads the
page itself: the script reaches nothing, so whatever fails is known by code, and never tells you something happened.
"""

from jess.commands.watching import cards, checking, commands, keeping, looking

__all__ = ["cards", "checking", "commands", "keeping", "looking"]
