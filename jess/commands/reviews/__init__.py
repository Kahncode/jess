"""
The weekly review and the goals review (features §10, tech §3.13, D125, D208), and what you settle in them.

Both are routines Jess ships, which you answer. The goals review's own is in `goals`; the rest is the weekly one's, or
both's.

Of both:

- `kinds`: what differs in words. `rows`: the review itself, one for each week or time, and its refusals. `parts`: the
  part you stopped at.
- `opening`: what the routine's run does, and how a review begins, with its questions and its card in the Inbox (`card`).
  `ending`: done, or skipped for that time.
- `loose_ends`: what it asks about, and `answering` your answer.
- `keeping_time`: the time kept in the Jess calendar, recorded by `time_commands`.

Of the weekly one:

- `weeks`: which week it plans. `routine`: its built-in parts.
- `last_week`: what came of each objective, by code, and your word on it. `other_goals`: your goals, each at its rhythm.
  `numbers`: those only you know. `next_week`: the objectives to keep or take out. `planning`: Plan my week.
- `read`: all of it, as the app shows it.
"""

from jess.commands.reviews import (
    answering,
    card,
    ending,
    keeping_time,
    last_week,
    loose_ends,
    next_week,
    opening,
    planning,
    read,
    routine,
    rows,
    time_commands,
    weeks,
)
from jess.commands.reviews.goals import closing, coming, saying
from jess.commands.reviews.goals import keeping as quarter_keeping
from jess.commands.reviews.goals import routine as goals_routine

__all__ = [
    "answering",
    "card",
    "closing",
    "coming",
    "ending",
    "goals_routine",
    "keeping_time",
    "last_week",
    "loose_ends",
    "next_week",
    "opening",
    "planning",
    "quarter_keeping",
    "read",
    "routine",
    "rows",
    "saying",
    "time_commands",
    "weeks",
]
