"""
Going through the notes after a meeting (features §5b, §18b): whichever app took them, and once they are there.

- `in_routines`: the part of a routine that asks for it. `in_the_wrap`: the evening wrap's word on those that never came.
- `meetings`: a meeting, from your calendars. `searching`: its one search, when it looks again and how it ends.
- `look_run`: one look. `attached`: the files of the event. `in_service`, `matching`: a connected service, and whether
  what it has is this meeting's.
- `keeping`: the notes as a source, copied or linked, which is gone through as any (`jess.commands.going_through`).
"""

from jess.commands.after_meetings import in_routines, in_the_wrap, look_run, searching

__all__ = ["in_routines", "in_the_wrap", "look_run", "searching"]
