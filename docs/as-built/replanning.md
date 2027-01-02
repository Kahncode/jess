# Planning the week, as built

When the [solver](scheduling.md#the-solver) runs, and what is done with what it finds.

## Replanning

One command reads the calendars, plans the week, writes it to the Jess calendar and says what changed
([features §7](../spec/features/03-planning-and-time.md), [tech §3.6](../spec/technical/03-time.md),
[D79, D84](../spec/decisions/d051-d100.md); migration 0039): `jess/commands/planning/`, `jess/api/plan.py`. The
[Week](web-plan.md#the-plan-on-the-week) calls it.

- **A run:** `POST /api/plan/replan` answers 202 with its run, kept in `plan_runs`, and queues the job `plan.run`.
  - One at a time: a second request gets the replan under way, or 409 `planning_now` while an exception is placed or a
    [first plan](#the-first-plan) is made or written. One asked for a coming week gets that 409 too while a replan that
    isn't for that week is under way.
  - An exception asked for during any run gets that 409 too.
  - A run whose job died is `interrupted`, and holds nothing back.
  - An [agent run](runs.md) that replans carries it out itself, with no job, in its own lease and change set
    (`plan_runs.asked_by_run_id`). Its start and its end reach the live stream as `plan_runs`.
  - `GET /api/plan` gives the run under way, the last replan, and what still doesn't fit; `GET /api/plan/runs/{id}` one
    run.
- **The job** (`replanning.py`) is a `long_job`, with no transaction open while the solver runs. It syncs every account,
  takes over what you changed in Google, gathers the week, and solves it in a thread. Then it holds the syncs and
  gathers again for the same moment: if anything differs, it starts over, four times at most (`kept_changing`).
  Otherwise the events and the blocks are written as one change set (`plan.write`), with the run's result in the same
  transaction. A plan that changes nothing writes nothing.
- **Refused** runs plan nothing and say why: `calendar_unread` with each calendar, `no_time_zone`, `no_jess_calendar`,
  `write_failed` with what is `left`, `kept_changing`, `no_longer_free`, `rule_unanswered` with the `rule`
  ([rules in your own words](scheduling.md#rules-in-your-own-words)) or `failed`. Activity tells it too.
- **What is planned** (`tasks.py`, `lengths.py`): active, unfinished finite tasks and open occurrences, yours or
  together, that aren't waiting, paused or blocked by something that isn't planned. Something with tasks under it gets
  blocks of its own only when it is an objective of these weeks. Nothing is placed while its space is
  [off](time-off.md#what-is-planned), but for what [you said is fine](time-off.md#what-is-still-fine), and the other
  spaces may then use that space's work windows. The past blocks of a task that can be split count as done.
- **Blocked:** a task comes after all that [blocks it](commands.md#what-blocks-an-item), and what blocks what it is in.
  - When one of those is to be planned but has no time, the task is among what didn't fit, with which (`waits_for`).
  - When one isn't planned at all, as when it waits on someone, the task is left out of the plan, and its page says
    what it waits for.
- **Travel** (`trips.py`): the trips of your appointments and of the blocks that don't move are taken time. A task to be
  placed brings its way there and back from home, or from [where you stay on a trip](trips.md#getting-around-there) when
  that is nearer, asked about for noon the next day, and tasks within 2 km of each other may share a trip. Travel that
  isn't known counts for nothing. Jess's own travel events aren't in the way of a plan, but for those you moved. The
  plan's trips are written right after it, by `travel.follow`.
- **What never moves:** pinned blocks, those of `fixed` items, those that started, those on a day alone, and any whose
  event Jess can't write.
- **The weeks:** `settings.planning_weeks`, 1 by default and 4 at most, this week included, as your weeks start.
  - A run can be asked for a coming week (`plan_runs.week`), as the [weekly review](weekly-review.md) does: it plans
    from that week on, up to the last of the weeks planned, with the objectives of those weeks, and what is before it
    stays.
  - The weeks then reach to that one, until it passed or the plan was undone, so a later replan keeps it up.
  - For due dates further out, up to 180 days, `feasibility.py` checks that the free time left is enough, also for what
    comes or was moved after the weeks planned, and sets `items.due_at_risk` when it isn't.
  - Changing the task's due date or length clears the flag until the next replan.
- **An event keeps its id** when its block moves; a title you gave it in Google, its description and its place stay.
- **Blocks you move** (`moving.py`, `following.py`): `POST /api/blocks/{id}/move` moves the block with its event and
  pins it; `/unpin` lets the next replan move it. After each sync, a block that isn't where its event is queues
  `blocks.follow_google`, which reads the event again at Google, moves the block and pins it, or removes it when the
  event was deleted. That time is then avoided for the task (`avoided_times`). Each is a change set of yours, or part of
  its turn's when a run moves the block, and undoing it in Activity puts the event back in Google too. None of them
  plans anything.
- **What didn't fit** has a typed reason, with `unmet` when no time of yours meets the hours it depends on, and its ways
  out, each a command with undo: `POST /api/plan/items/{id}/next-week` (`items.plan_from`: the first week after those
  planned), drop, a length (`PATCH /api/items/{id}`; the next replan uses it), or `POST /api/plan/exceptions` for the
  one firm rule in the way (409 `no_exception` for a rule that isn't `ask_first`, or a finished task).
  - That last one is a run too: it places the task at the time shown, beside a plan that stays as it is, or is refused
    as `no_longer_free`.
  - Your yes is kept in `plan_exceptions` until the end of the weeks planned, so a replan leaves the task there.
- **Finished or dropped early** (`freeing.py`): the task's blocks to come go in the same change set. A job deletes their
  events right after and adds them to that change set, so its undo brings back all three. A block under way stays.
- **Tests:** `tests/test_replanning.py` (the whole with its undo, calendars unread, a plan cut short at each write,
  changes meanwhile), `tests/test_blocks_and_ways_out.py` (pins, deletions, exceptions, freeing, and the invariant that
  no run drops a task or breaks a firm rule), on `tests/planning_desk.py`.

## The first plan

Shown before it is written, the only one that is ([features §4b, §7](../spec/features/02-onboarding-and-capture.md);
migration 0042): `draft.py`, with the runs and the job of a [replan](#replanning). The
[onboarding's step](web-settings.md#its-steps) shows it.

- **To show it:** `POST /api/plan/first` starts a run of the kind `preview`, or gives the one under way (409
  `planning_now` during a replan or an exception). It syncs, gathers and solves as a replan does, then ends `planned`
  with the plan as its `result`, and writes no event and no block. Its block ids are for that answer alone. The run
  keeps the plan and a digest of all it was made from (`plan_runs.draft`). 409 `no_jess_calendar`, `no_time_zone` or
  `nothing_to_plan` when there is nothing to show.
- **Your yes:** `POST /api/plan/first/{run_id}/keep` starts another run (`keeps`). It syncs, and reads everything again
  for the moment the plan was made for. With the same digest, that plan is written as it was shown, in one change set,
  and the run becomes a `replan`: from there on it is one like any other. Travel is worked out again, but no block moves
  for it.
- **When something changed since,** in a calendar, a task or a rule, or when one of its times has begun, nothing is
  written: the run plans again and ends as a `preview`, with the new plan to show. Nothing is planned in the 15 minutes
  after a preview, so there is time to read it (`TIME_TO_READ`).
- **Until a plan is written,** nothing else counts a preview: Jess keeps nothing up by itself, and the Week has no last
  replan. `GET /api/plan/first` says whether one was written and not undone (`kept`); a replan that placed no block
  doesn't count.
- **Tests:** `tests/test_first_plan.py` (nothing written before the yes, then exactly what was shown, with its undo; a
  calendar, a task or the time that changed; nothing to show).

## Between replans

New tasks take free time, appointments push blocks aside, and the rest is asked about
([features §7](../spec/features/03-planning-and-time.md), [tech §3.6](../spec/technical/03-time.md),
[D86](../spec/decisions/d051-d100.md); migration 0041): `jess/commands/planning/`.

- **One job**, `plan.keep_up` (`keeping.py`), a `long_job` like a replan's: it syncs every account, gathers, searches
  with no transaction open, then holds the syncs and gathers again before it writes. A calendar that can't be read, or a
  [rule in your own words](scheduling.md#rules-in-your-own-words) that doesn't answer, ends it there, with nothing
  placed, moved or asked. It does nothing before your first replan, or the [first plan](#the-first-plan) you kept.
- **What queues it** (`arriving.py`): an item you add, change or choose for a week, 15 seconds later; a sync, or a
  change of what you are [off](time-off.md) from, when a block is on something not dealt with yet or a new task for
  these weeks is ready.
  - One waits at a time, beside a check that tries again later.
  - The routine `plan.check` (`checking.py`), turned on by the worker after the first replan (turned off, it stays off),
    queues it each day at 04:30 UTC to look over the whole plan too, trying again during the day when a calendar can't
    be read.
  - So does a replan that planned something after its due date, that leaves a pinned block on something else, or that
    found no time for a task that [may ask for one in your time off](time-off.md#what-may-ask).
- **Without a yes, three things only**, each written as `plan.write`:
  - **A new task for these weeks** (D111), due by the end of the last week planned or an objective of one of the weeks
    planned, takes free time within all of its rules, those "when possible" included. Any other waits for the next
    replan, however it was added. It is new (`new_tasks`) until it was looked at once with a length and nothing holding
    it.
  - **A block something else is on,** or in time its space is [off](time-off.md), moves to the next free time within
    your hours and before its due date, over a break only if it must, and over a day's limit only [when it is urgent or
    due](scheduling.md#days-longer-than-your-limit). All of them together are one change set: one line, one undo. Those
    pinned, or with nowhere to go, stay and are reported in one card.
  - **A task that slipped** takes its next free time: see [below](#what-slipped).
- **Travel** counts as in a [replan](#replanning) (`get_around` in `fresh.py`), with the way to the blocks that stay and
  back taken too (`trips_beside`), so nothing is placed on a trip. A trip alone never moves a block, nor raises a card:
  the next replan counts it. What is written queues `travel.follow`.
- **Nothing is done twice:** a conflict dealt with is kept in `seen_conflicts` by the block and both times, until the
  block is over, whether this job moved the block or a [replan](#replanning) moved or removed it. So what you undo isn't
  done again.
- **Cards** (`offers.py` and `late.py` find what to offer, `offer_words.py` writes it, `cards.py` raises it): one matter
  for each task, `plan.task:<item>`, and one for all the conflicts, `plan.conflicts`.
  - `plan.no_fit`: a task due in the weeks planned that has no time before then, with the ways out that exist. A replan
    raises it too.
  - `plan.moves`: times to say yes to. What would move for an urgent or due task; blocks on something else; a task
    planned after its due date, with an earlier time, the exception that would give one, or neither; a task that only
    fits [during your time off](time-off.md#what-may-ask), the one such card that expires.
  - Settled in the Week or by the task's own change, the card closes in that change set (`settled.py`), and its undo
    opens it again. A replan and the daily check close those that no longer hold, in a change set of their own
    (`plan.close_cards`). So it does when the blocks it is about move or go, in Jess, in Google or with their finished
    task; the card about conflicts keeps those that are left (`follow_blocks` in `cards.py`). Dismissed or answered, it
    stays closed until its due date, its length, the rule in the way or its ways out change.
- **A yes** (`answering.py`) reads the calendars and writes in the request, as one change set with the answer:
  `plan.answer` for times, `plan.way_out` for next week and drop.
  - It does exactly what the card kept (`decisions.about`).
  - When a time was taken meanwhile, nothing is written, the answer says so, and the card stays open as a new version
    with what is free now.
  - The same goes for an exception allowed in the Week that is refused as `no_longer_free`: the task's open card shows
    what is free now.
  - 409 `calendar_unread` when a calendar can't be read, `rule_unanswered` when a rule in your own words doesn't answer.
- **Tests:** `tests/test_between_replans.py` (the two cases, the invariant that nothing else moves or is placed,
  calendars unread), `tests/test_between_replans_travel.py` (trips) and `tests/test_plan_cards.py` (one card for each
  matter, settling on both sides, each answer).

### What slipped

A planned block that passed, its task not done ([features §7](../spec/features/03-planning-and-time.md),
[tech §3.6, §3.13](../spec/technical/03-time.md); migration 0079).

- **When:** the routine `plan.slipped` (`end_of_day.py`), turned on with the daily check, queues `plan.keep_up` when
  your work ends, and again 30 minutes before the first window of the day. It follows your windows, and turned off, it
  stays off. When a calendar can't be read, or a rule in your own words doesn't answer, nothing moves: Activity says
  why, once, if something waits for a new time, and the job tries again later, six times at most.
- **What counts** (`passed.py`): a timed block of the last 7 days, its task open with no time to come. A task split over
  several blocks slips once all of its planned time passed. A block on a day alone, a task with tasks under it and a
  repeating one whose occurrence hadn't come yet don't slip. Each is kept once in `passed_times`, so undoing a new time
  doesn't have it found again. A [replan](#replanning) keeps those it finds too, whether or not it gives them a time.
- **Its new time** (`slipping.py`, with no input or output) is the first one free in the weeks planned: within all of
  its rules, those "when possible" included, before its due date, after what it waits for, on no other block. It is a
  new block, the passed one stays where it was, and nothing else moves. All of them together are one change set: one
  line, one Undo, which takes the events back out of Google too.
- **A question instead,** with the matters and the cards above, when another task would have to move, when its due date
  would be missed or passed, when only a rule would give it time, or when the weeks are full. Each has the ways out that
  exist. One that waits for something with no time to come gets neither a time nor a card, and is looked at again the
  next time.
- **"I did it"** frees its new time with the task's own change (`freeing.py`), as for any task.
- **Put off** is counted from `passed_times`: how often a time passed since the task was last worked on. That is a note
  of yours, a status you set to in progress, a step under it done, an occurrence done, or an answer to the card. A time
  an event of your calendar was on isn't counted, nor one during a trip that the task
  [waits out](trips.md#what-waits-until-you-are-home), and one you moved yourself once it had passed is.
- **The third time** gives no date.
  - One card (`plan.in_the_way`, `in_the_way.py`) asks what is in the way, with the times it had beside it. Its matter
    is its own, `plan.in_the_way:<item>`, and Later leaves it in the Inbox. Until you answer, a replan gives the task no
    time either.
  - The answer opens a chat (`jess/chat/in_the_way.py`) about the item, started from its history and what you chose, and
    gives its id (`chat_id`) so the app shows it.
  - Finishing or dropping the task closes the card at once, and working on it does at the next look.
  - Open again without progress, the task is asked about again before it gets a date.
- **By day:** `GET /api/plan/slipped/{day}` (`slipped_day.py`) has what passed that day, how often each was put off,
  where each went, and the calendar that can't be read when that is why something waits.
- **Tests:** `tests/test_slipped.py` (each case, Undo and Google, an unread calendar) and `tests/test_slipped_never.py`
  (a property test: nothing else moves, and no new time is past, after its due date or against a rule).
