# Research before a task

A task that needs something found out has it on its log when its day starts (features §11,
[tech §5.4](../spec/technical/05-connectors.md)). Code: `jess/commands/research/`, `jess/agents/task_research.py`.

## When

- **The routine** `tasks.research`, "the research before your tasks", runs at 01:00 [where you are](trips.md). It turns
  itself on once there is a models' key: its first try, minutes later, looks at what is left of that day. Turned off
  afterwards, it stays off.
- **The tasks:** those planned for the day that starts which are the user's own, finite, active and open. Nothing may
  hold them: waiting, blocked, set aside, kept from Jess, in a paused space, with open steps, or another agent on it
  (`item_work/holding.py`).
- **One run each,** a model's own with no tool, charged to the task and to the routine. A day with no task to look at is
  skipped, and calls no model.

## What a run does

1. The `classifier` model reads the task once, its notes and log included, and writes the question to look up, or none
   (`prompts/needs-research.md`). It is told to put nothing about the user in it: only the prompt asks for that, no code
   checks it.
2. [The researcher](web-research.md) gets that question and nothing else. An address in it is opened only if the user
   wrote it.
3. The report goes on the task's log as Jess's note: the question, the answer, the pages as links, and what couldn't be
   read. The run is tainted, so the note counts as maybe someone else's words. An answer with no page behind it isn't
   put on the task.

## Never twice

`task_research` has a row for each look, with a digest of the task's title and notes.

| State | Looked at again |
| --- | --- |
| `nothing`: nothing to look up, or nothing found | once its title or notes change |
| `done` | once they change, and 14 days later at the earliest |
| `failed`, or cut by a restart | the next night the task is planned |
| `limited`: a spending limit stopped it | the same |

## At a spending limit

No run is queued. The [evening wrap](brief-and-wrap.md) says so in one row of its Tomorrow part, also on a day with
nothing else to say, when tomorrow has a task to look at. Not on the eve of a new month, when limits start again.

## Tests

`tests/test_task_research.py`, on `tests/web_desk.py`: an invented web, and a model that obeys orders it finds in a
task.
