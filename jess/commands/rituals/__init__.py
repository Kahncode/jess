"""
Rituals (features §10, tech §3.13, D156): routines made of parts, all of it yours.

- `spec`: what a ritual is, as you give it. `rows`: its rows. `commands`: adding, changing and removing one.
- `kinds`: the parts built in, each a query registered in code. `schedule`: when a ritual runs, from your `hours`;
  `following`: its next wake, moved as they change.
- `routine`: a ritual as the time engine runs it, and the script of its run. `word_run`: the first lines, by a model.
  `part_run`: a part of your own, by an agent; in a ritual you answer it is a chat (`jess.chat.rituals`). `told`: what
  either is told of it. `trying`: one tried before it is saved, which only reads.
- `shipped`: those that come with Jess: the morning brief and the evening wrap, whose parts are in
  `jess.commands.briefing`, and the weekly review, in `jess.commands.reviews`. `result`: the line that says what a run
  of the first two found. `facts`: the rows as a model words them.
- `keeping`: what comes out of a part, on a page of the brain. `read`: what a run showed.
"""

from jess.commands.rituals import (
    commands,
    following,
    hours,
    keeping,
    kinds,
    part_run,
    read,
    routine,
    rows,
    schedule,
    shipped,
    spec,
    told,
    trying,
    word_run,
)

__all__ = [
    "commands",
    "following",
    "hours",
    "keeping",
    "kinds",
    "part_run",
    "read",
    "routine",
    "rows",
    "schedule",
    "shipped",
    "spec",
    "told",
    "trying",
    "word_run",
]
