# Goals

Every goal has a number: where it is, where it should be by now, and how it goes (features §3; D204). The code is
`jess/commands/goals/`, its tables `jess/db/goal_models.py` (migration 0130), the chat's tools `jess/tools/goals.py`. In
the API, in chats and [on screen](web-plan.md#how-a-goal-goes).

## Where the number comes from

A goal has one measure, or none. `measures.set` gives it a name, a unit, a start, a target and how it is known;
`measures.remove` takes it away. Both, and each reading, can be undone.

| How | The number |
| --- | --- |
| No measure | The work done for the goal, in % |
| `derived` | One step from the start towards the target, up or down, for each task finished for the goal, since its time box began if it has one |
| `asked` | What you say, with how often to ask: `measures.add_reading`, now or at a time in the past |
| `script` | What a script reads on a page or from a connected app, each day unless set otherwise (15 minutes to a week) |

- **The work done** (`work.py`) is that of every task under the goal or that serves it, at any depth, each counted once,
  by the time it takes. A task without a length counts for 30 minutes. A repeating one counts each time it was done, and
  the times due that weren't. Dropped tasks, and those not accepted yet, don't count.
- **Nothing serves it:** `nothing_serves` is true, and there is no number.
- **Key results** are the goals in a goal, each with its own number (`key_results`).
- **The same number** keeps its readings when its start, target or dates change. Another name, unit or source is another
  number, and starts without any.

## How it goes

`standing.py`, in code: a straight line from the start to the target's date says where the goal should be today
(`should_be`), exactly, with no margin. It works the same for a number that goes down.

- **The dates** are the item's own: its time box, else the day it was added and its due date. Without a start, the line
  begins at the first reading, and on its day.
- **`going`** is `reached` at the target or past it, `on_track` at the line or past it, `behind` otherwise, and
  `unknown` without a date or a number. So a goal without a date is never behind.

## Read by a script

The worker starts a look at each measure that is due (`looking.py`), three at a time. None starts once the goal ended,
or while Jess is paused on it. It goes by the path of [Tell me when](watching.md): the same rules for what may be read,
the same checks for orders, a script of [the library](scripts.md) written at the first look by a model with no tool,
tried on the page of that day, then used without a model.

- **A failed look** adds no reading. The last one stays, `read_at` says when it was read, and `cannot_read` why it can't
  be now. The same number again only moves `read_at`.
- **A page made again:** after three looks that don't recognise it, the script is written again, once.
- **Nothing there says the number:** Jess looks no more until the measure is set again, or an undo brings back another
  page or app: that one is looked at at once.
- **Someone else's words** reach a run with no tool, whose one command, `measures.keep_read`, is refused for any measure
  but the one the run was started for.

## Proposing a measure

Two minutes after a goal is added without a measure, and only on its first day, one typed call (`proposing.py`) thinks
of up to three ways to measure it: a read of a connected app, a page whose address is in your own words, its tasks, or
asking you. Code checks each one and writes its words on a `goals.measure` card, with the work done as the last answer.
Nothing is set before your answer, and undoing it opens the card again. Setting a measure yourself closes the card. A
goal made from someone else's words is given no app to read and no address.

## In chats and the API

- **Tools,** for a chat alone: `goals_read`, `goals_measure`, `goals_add_reading`, and `goals_serve`, which links what
  serves a goal or takes the link away. A goal itself is an item, added and changed as any other. An address has the
  rules of [Tell me when](watching.md#asking).
- **Routes:** `GET /api/goals` (the number of every open one, in a flat list: those in another goal too, at any depth),
  `GET /api/goals/{id}` (with its last 100 readings), `PUT` and `DELETE /api/goals/{id}/measure`,
  `POST /api/goals/{id}/readings`.
- **[The goals review](goals-review.md)** goes through the goals for the year. **The weekly review** goes through
  [the others](weekly-review.md#what-is-in-it), asks for the numbers only you know, and suggests the next steps of goals
  that are behind [right after what is due](weekly-review.md).

## Progress of projects

`progress` of an item (`jess/commands/items/lists.py`): done against total time, `share_done`, the share of the work
done by the time it takes (a task without a length counts for 30 minutes), and `grew_min`, how much more open work it
has than four weeks ago, or than at the end of its first week for a newer one; 0 when it has no more. A task split since
counts as it was then. Projects says it on a project with an end. An ongoing one has what was done in the last week and
month.

## Tests

`tests/test_goals.py`: the line, the work done, measures with their undo, and a project that grew.
`tests/test_goal_measures.py`, on an invented web and a fake model: a number that comes in by itself and one that can't
be read, a page's words that can do nothing else, the card, and a chat. The order of the suggestions is in
`tests/test_weekly_review.py`.

**Not yet:** the screens of [the goals review](goals-review.md) (M16).
