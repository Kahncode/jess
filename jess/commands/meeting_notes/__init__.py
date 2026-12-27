"""
Notes before a meeting with other people (features §14): what it is about, what is open between you, who is there.

They stay in Jess. The API alone gives them, with the event: no tool answers them, so no run can pass them on.

- `choosing`: today's meetings that need notes, and what makes them needed again.
- `gathering`: what is known of the people there: who they are, your last contact, your open items, your emails.
- `reading`: what a model is told, and its one typed answer.
- `making`: the run that makes them, tainted and with no tools.
- `routine`: "Notes before meetings", every 15 minutes.
- `views`: the notes, as the API gives them.
"""

from jess.commands.meeting_notes import making, routine

__all__ = ["making", "routine"]
