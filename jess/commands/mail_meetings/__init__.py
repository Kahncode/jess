"""
A meeting agreed by email (features §14): its event and invitation on one card, when no event of yours is for it.

- `waiting`: the threads where a time to meet is discussed, and those to look at.
- `reading`: what the model is told of a thread, and its typed answer.
- `settling`: when and how long it is, with whom, by code.
- `matching`: the event that is there for it already.
- `asking`: the card, or the question about what the emails leave unclear.
- `looking`: all of it, in the run that sorts the mail.
- `closing`: the card closes once an event for it arrives.
"""

from jess.commands.mail_meetings import asking, closing, looking, matching, reading, settling, waiting

__all__ = ["asking", "closing", "looking", "matching", "reading", "settling", "waiting"]
