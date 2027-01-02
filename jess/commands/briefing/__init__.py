"""
The morning brief and the evening wrap (features §10): their parts, each a query that shows nothing when it has nothing.

- The brief's: `day`, `matters` (the three that matter most, and what is coming), `mail` (what to answer), `questions`
  (what to decide), `since` (since yesterday) and `waiting`. The wrap's: `wrap` (done, slipped, and a day with nothing), `began`,
  `questions`, `send_list` and `day` (tomorrow). `slipped`: what slipped on a day, for both.
- `evening`: the day a wrap is about, the same for all its parts.
- `returning`: the briefing after time off: what needs you, what waited for you, and what happened.
- `asking`: how long a task took, as the wrap asks.

The routines themselves are in `jess.commands.routines.shipped`.
"""

from jess.commands.briefing import (
    asking,
    began,
    day,
    examples,
    mail,
    matters,
    questions,
    returning,
    send_list,
    since,
    slipped,
    waiting,
    wrap,
)

__all__ = [
    "asking",
    "began",
    "day",
    "examples",
    "mail",
    "matters",
    "questions",
    "returning",
    "send_list",
    "since",
    "slipped",
    "waiting",
    "wrap",
]
