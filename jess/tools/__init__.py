"""
The tools a run may use (tech §1.4, §4.1): what is offered to a model, and what runs when it asks.

- `registry`: a tool: its name, its arguments, the kinds of run it is given to, and the only commands it may run.
- `grants`: which tools a run gets, from what kind of run it is, and the commands no tool may go beyond (D93).
- `executor`: runs one call: refuses what wasn't granted, records the call, and what it loaded (`loaded`).
- `items`, `labels`, `plans`, `calendar`: your items, and your plan. `people`: who they are with. `asking`: what needs your tap, as a card.
- `brain`: what Jess knows, searched, read, and kept.
- `effects`: what a tool with an effect outside Jess calls. `own_events`: your own events, created, moved, changed and
  canceled so. `event_guests`: their guests, invited and removed.
- `mail`: your emails found, written as drafts, and a message handed over.
- `rituals`: your rituals, asked to change by a card, and what comes out of their parts.
- `reviews`: the weekly review, opened and settled in a chat.
- `free_times`: three free times for a meeting, to offer someone.
- `questions`: asks you something, and waits for the answer.
- `code`: Python, a shell, git and a download, run in the sandbox (`sandboxed`), and what they may reach (`ways_out`).
  `files`: the files of the task they work on.
- `scripts`: the script library: found and read. `scripts_writing`: changed, once checked. `scripts_running`:
  one of its scripts, run.
- `skills`: the skills: found, read to be followed, and corrected. `skills_writing`: one written. `theme`: the draft of
  the user's own look.
- `services`: the tools of the servers you connected.
- `sources`: the files you added, searched and read.
- `writing`: the two tools of the interview about how you write.
"""

from jess.tools import (
    asking,
    brain,
    calendar,
    code,
    effects,
    event_guests,
    executor,
    files,
    free_times,
    grants,
    items,
    labels,
    mail,
    own_events,
    people,
    plans,
    questions,
    registry,
    reviews,
    rituals,
    sandboxed,
    scripts,
    scripts_running,
    scripts_writing,
    services,
    skills,
    skills_writing,
    sources,
    theme,
    ways_out,
    writing,
)

__all__ = [
    "asking",
    "brain",
    "calendar",
    "code",
    "effects",
    "event_guests",
    "executor",
    "files",
    "free_times",
    "grants",
    "items",
    "labels",
    "mail",
    "own_events",
    "people",
    "plans",
    "questions",
    "registry",
    "reviews",
    "rituals",
    "sandboxed",
    "scripts",
    "scripts_running",
    "scripts_writing",
    "services",
    "skills",
    "skills_writing",
    "sources",
    "theme",
    "ways_out",
    "writing",
]
