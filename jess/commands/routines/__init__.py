"""
Routines made of parts (features §10, tech §3.13, D156, D165), all of it yours.

- `spec`: what a routine is, as you give it. `rows`: its rows. `commands`: adding, changing and removing one. `in_use`: the
  scripts and the skills its parts may run.
- `kinds`: the parts built in, each a query registered in code. `schedule`: when a routine runs, from your `hours`;
  `following`: its next wake, moved as they change.
- `running`: a routine as the time engine runs it, and the script of its run. `word_run`: the first lines, by a model.
  `part_run`: a part of your own, by an agent; in a routine you answer it is a chat (`jess.chat.routines`). `told`: what
  either is told of it. `trying`: one tried before it is saved, which only reads.
- `away`: what time off holds back. `returning`: when you are back, for the return briefing. `leaving_out`: the rows
  about what is off.
- `shipped`: those that come with Jess: the morning brief, the evening wrap and the return briefing, whose parts are in
  `jess.commands.briefing`, and the two reviews, in `jess.commands.reviews`. `result`: the line that says what a run
  of the first two found. `facts`: the rows as a model words them.
- `keeping`: what comes out of a part, on a page of the brain. `read`: what a run showed.
"""

from jess.commands.routines import (
    commands,
    following,
    hours,
    keeping,
    kinds,
    part_run,
    read,
    rows,
    running,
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
    "rows",
    "running",
    "schedule",
    "shipped",
    "spec",
    "told",
    "trying",
    "word_run",
]
