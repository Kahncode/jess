# Jess's own tasks

What is built of Jess working on tasks (features §9, tech §1.8): `jess/commands/item_work/` (when it runs),
`jess/agents/task_work.py` and `task_end.py` (the run and its end), `jess/tools/task_work.py` (asked for in a chat);
table `item_work`, one row for each piece of work, one going on per task at most.

## What starts it

- **A task becomes Jess's:** its `owner` is `jess`, it is finite, open and kept. A follower of the command layer
  (`keeping_up.look`) runs at the end of every change set that touches a task or what holds one, so the run is queued in
  the same transaction.
- **You ask in a chat:** `task_work` runs the command `items.work`, only with words you wrote in that chat. On a task of
  yours, Jess prepares what you asked. It takes the place of the work under way on that task, and opens again one that
  is done.
- **You say yes to [work it offers](work-offers.md)**, or allow its kind: on a task of yours too. Once that yes is
  undone, the work is let go.
- **Only you give Jess a task.** Outside a chat, `items_create` and `items_change` refuse `owner: jess`, and
  `items_split` refuses a task of Jess's, whose steps would be too. So no run starts another by itself.
- **A repeating task** is worked on for each of its times, once it has come. Asked for beside them ("not right" after
  one is done, or before the next has come), it is worked on at once, finishes none of them (`off_schedule`), and the
  next still has its own run.
- A change made by another agent of yours, which can't read all that may hold a task, is picked up by the worker's next
  pass, within a minute.

## What holds it

`holding.py` says what: Jess paused on the task or anything it is in, its space paused, not kept yet, set aside,
waiting, blocked, open tasks under it, another agent at work, or a spending limit.

- The task shows it (`jess_at_work` of `GET /api/items/{id}`).
- What starts to hold a task stops the run under way, in the same transaction, and another follows once nothing does.
- Open tasks under it are the exception: they keep a run from starting, but stop none, as they may be part of its work.
  Those [Jess left for you](slow-burn.md#what-jess-prepares) keep it from nothing it prepares.
- A run stopped after it [may have acted outside Jess](#how-it-ends) isn't followed by another: the card says so.
- The worker's pass finds what only time ends.

After a limit stopped a run, the next starts once the limit has more room than was left, or a day later. It goes on from
where the stopped one was, so nothing is done twice. After any other stop, only a run that had gone on from an earlier
one, as with your answer, is followed by one that does; any other starts anew.

## The run

A background run with that run's tools, less those that finish, drop, bring back or set aside a task, or have it wait:
code alone does that, from how the run ends. It reads the task, up to four things it is in, what was asked, your words,
and what its earlier runs already did outside Jess, each text from outside checked and marked. It starts tainted when
the task, or the chat that asked, is.

It parks on a question or an approval, or while [all its models rest](models.md#models-and-costs), and goes on, with the
code of [a chat's work](chat.md#work-in-the-background).
While something holds the task, an answer waits, unless it is only the open tasks under it.

## How it ends

`TaskEnd` is typed, and `apply_end` applies it with the run's end in one transaction. The result is a note in the task's
log.

| `how` | What code does |
| --- | --- |
| `done` | Finishes a task of Jess's, listed in the evening wrap as "Done by me" with Undo. Leaves one of yours open, with [what is left for you](slow-burn.md#what-jess-prepares) as its steps when it is work Jess offered on what you never get to. When it can't be finished, the card says why |
| `progress` | Another run, unless its result repeats an earlier one or it is the third in a row: then the card |
| `needs_you` | One question card. The answer starts the next run, once. With `ready`, the work is done and only a choice is left |
| `waiting` | The task waits on them, and Jess looks again on the day it said, tomorrow at the earliest, or on the day you move it to |
| `failed` | The card, with why |

**The card** (`items.stuck`) gives the task back, tries again, with what was asked and your words, or sets it aside. For
a task of yours: try again, or leave it to you.

**Not right:** `task_work` with `not_right` keeps your words as a comment on the task, on the work they are about and on
the skills it followed, then starts again with them.

**Cut short:** what the run wrote is undone and it starts again, counted among the three in a row; at the third, or when
what it wrote was changed since, the card. When it may have acted outside Jess (an effect made or under way, a request
that isn't a read, a program still running), it isn't repeated: the card says so. A run you stop yourself ends without a
word.

**Undo** of a finished task opens it again, and starts no run.

## On screen

[The task's page](web-plan.md#jess-on-it) and [the Inbox](web-today.md#what-jess-learned-and-the-work-it-takes) show it.
`ItemDetail` has `jess_at_work`, `jess_made` (the last note of its work) and `jess_paused_since`. Its cards have beside
them the task, what was found and how (`item_work/views.py`). The engine writes `item_work` with no change set, so a
trigger (`0124_work_on_screen.py`) tells the open apps each time its state or what it is at changes.

## A task you do together

Its `owner` is `together`. Jess prepares its part before the task's time, then is there when it comes (features §9a):
`jess/commands/item_work/together.py`, `jess/commands/notifications/together.py`, `jess/chat/together.py`. What was
prepared, and the chat, are one row of `together_tasks` for each task, or for each time of a repeating one;
migration 0122.

- **Preparing:** the same run as above, with `item_work.together`, started by the same follower and pass: from 01:00 in
  the night before its block, or at once when it is planned later than that. It is held by what holds any work. Once:
  again only when the task's title or notes changed since, by anyone but that run, or when the last one was let go
  before its end, as when the task was closed and opened again. Not when it moved. It can't ask a question (no
  `ask_user`), and ends with `done` or `failed` alone. `done` needs `opening`, what the chat begins with, and leaves the
  task open.
- **Its time:** the wake `together` (`wakes.block_id`), at the start of each block of such a task. Database triggers on
  `blocks` and on the task's owner write it, so it moves with the block and goes with it, whoever changed it. A block
  with a day and no time has none.
- **When it comes:** `together.came` opens a chat named after the task, by code alone: its first message is what Jess
  says of its part, or that it has nothing yet, or why it failed. The same chat when the task comes again at another
  time, and one for each time of a repeating task. Then the [notification](notifications.md). Off in Settings, the chat
  is there all the same. Claimed late, as after Jess was offline, it still comes while the block lasts. Nothing comes,
  no chat either, when the task is closed or its block moved meanwhile, or while Jess is paused on the task or its
  space.
- **Prepared only after the chat opened,** it is said there, as a message of Jess's. The chat's turns have the sources
  of each run that prepared something told there.
- **Not done by its end,** it [slipped](replanning.md#what-slipped) as any task does.

## Tests

`tests/test_together.py` has a task you do together. The rest:

`tests/test_task_work.py`, `tests/test_task_work_on_screen.py`, `tests/test_task_work_limits.py` and
`tests/test_task_work_security.py`, on `tests/task_desk.py`.
