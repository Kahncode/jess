"""
The tools a run may use (tech §1.4, §4.1): what is offered to a model, and what runs when it asks.

- `registry`: a tool: its name, its arguments, the kinds of run it is given to, and the only commands it may run.
- `grants`: which tools a run gets, from what kind of run it is, and the commands no tool may go beyond (D93).
- `executor`: runs one call: refuses what wasn't granted, records the call, and what it loaded (`loaded`).
- `blockers`: what an item waits for.
- `items`, `labels`, `plans`, `calendar`: your items, and your plan. `people`: who they are with. `asking`: what needs your tap, as a card,
  and `own_rules`: a planning rule in your own words. `time_off_rules`: what is still fine while you are off.
- `brain`: what Jess knows, searched, read, and kept.
- `effects`: what a tool with an effect outside Jess calls. `own_events`: your own events, created, moved, changed and
  canceled so. `event_guests`: their guests, invited and removed.
- `mail`: your emails found, written as drafts, and a message handed over.
- `routines`: your routines, asked to change by a card, and what comes out of their parts.
- `goals_reviews`: the goals review, in the same way.
- `reviews`: the weekly review, opened and settled in a chat.
- `goals`: how your goals go, what measures them and what serves them, in a chat.
- `free_times`: three free times for a meeting, to offer someone.
- `questions`: asks you something, and waits for the answer.
- `code`: Python, a shell, git and a download, run in the sandbox (`sandboxed`), and what they may reach (`ways_out`).
  `files`: the files of the task they work on. `project_files`: those kept with its project, every version of them.
- `scripts`: the script library: found and read. `scripts_writing`: changed, once checked. `scripts_running`:
  one of its scripts, run. `in_scripts`: the tools one may call, `script_calls`: its calls, answered, and `deciding`:
  its typed questions to a model.
- `for_agents`: what another agent of yours asks for in its chat, as its key's own.
- `skills`: the skills: found, read to be followed, and corrected. `skills_writing`: one written. `theme`: the draft of
  the user's own look.
- `services`: the tools of the servers you connected. `services_in_scripts`: the one by which a script uses them.
- `watching`: a page, or a read of a connected service, watched until something happens there, from a chat.
- `imports`: a dump, listed and read by the run that groups it, and an import started or paused in a chat.
  `imports_from_apps`: an app you connected, read for one. `import_apps`: what the script that reads it may use.
- `sources`: the files you added, searched and read.
- `drive`: files in Drive, found and read there. `drive_changes`: created, changed, moved, shared and deleted, as effects.
- `web`: a question for a researcher, and that one's two tools, to search and open a page.
- `trips`: your trips, read, and asked to change by a card.
- `task_work`: puts Jess to work on a task, from a chat.
- `auto_reply`: Gmail's automatic reply while the user is away.
- `writing`: the two tools of the interview about how you write.
"""

from jess.tools import (
    asking,
    auto_reply,
    blockers,
    brain,
    calendar,
    code,
    connections,
    deciding,
    drive,
    drive_changes,
    effects,
    event_guests,
    executor,
    files,
    for_agents,
    free_times,
    goals,
    goals_reviews,
    grants,
    handing_over,
    holidays,
    import_apps,
    imports,
    imports_from_apps,
    in_scripts,
    items,
    labels,
    mail,
    own_events,
    own_rules,
    people,
    plans,
    project_files,
    project_files_shared,
    questions,
    registry,
    reviews,
    routines,
    sandboxed,
    script_calls,
    scripts,
    scripts_running,
    scripts_writing,
    services,
    services_in_scripts,
    skills,
    skills_writing,
    sources,
    task_work,
    theme,
    time_off,
    time_off_rules,
    trips,
    views,
    watching,
    ways_out,
    web,
    websites,
    writing,
)

__all__ = [
    "asking",
    "auto_reply",
    "blockers",
    "brain",
    "calendar",
    "code",
    "connections",
    "deciding",
    "drive",
    "drive_changes",
    "effects",
    "event_guests",
    "executor",
    "files",
    "for_agents",
    "free_times",
    "goals",
    "goals_reviews",
    "grants",
    "handing_over",
    "holidays",
    "import_apps",
    "imports",
    "imports_from_apps",
    "in_scripts",
    "items",
    "labels",
    "mail",
    "own_events",
    "own_rules",
    "people",
    "plans",
    "project_files",
    "project_files_shared",
    "questions",
    "registry",
    "reviews",
    "routines",
    "sandboxed",
    "script_calls",
    "scripts",
    "scripts_running",
    "scripts_writing",
    "services",
    "services_in_scripts",
    "skills",
    "skills_writing",
    "sources",
    "task_work",
    "theme",
    "time_off",
    "time_off_rules",
    "trips",
    "views",
    "watching",
    "ways_out",
    "web",
    "websites",
    "writing",
]
