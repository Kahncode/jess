# Days and the week, as built

What is read from the plan: times to offer, the Week and a day.

## Free times for a meeting

Three times to offer someone in a message ([features §14](../spec/features/05-routines-and-daily-work.md); migration
0071): `jess/commands/free_times/`, given by the tool `calendar_free_times` (`jess/tools/free_times.py`) to every run
but a sub-run. Code finds them, on the [solver](scheduling.md#the-solver): no model does.

- **What it takes:** how long, the space, whom it is with (by name or id), the place when you go somewhere, and the
  days, from tomorrow and for two weeks when not said, 32 at most. A name that is nobody's, or several people's, is
  asked about, and nothing is looked for.
- **What a time respects:** one of your windows, the hours of each person whose hours are known, your calendars after a
  sync, every planned block, which stays where it is, the trips of all that, and the way there and back.
  - The rules are those of a task of that space.
  - The gap you want after each meeting is after this one too, and the most you work on one task in one go isn't about
    it.
  - Rules that are always so or ask first hold, as do your hours, days and no-go times whatever their strength.
  - A limit or a break you want when possible gives way only when nothing else is left, and the time says so
    (`over_a_wish`).
- **Which three:** the soonest, each on a day of its own while other days have room, and never two that overlap, even
  when one ends after midnight, from a quarter of an hour when that day has one.
- **When there is none,** the answer says why: a calendar that can't be read or a rule in your own words that doesn't
  answer (`refusal`), or whose hours never meet (`unmet`). It also says whose hours aren't known, and when no travel was
  counted for the place.
- **Nothing is held.** What was found for someone is kept in `offered_times`, in the place of what the same people were
  offered before. After each sync, an email from an address you know of theirs, or an event they are invited to, new or
  at one of these times, ends the offer. Otherwise, once an event of yours is on one of the times, a card says it is
  taken (`meetings.time_taken`, neither of whose answers changes anything), once for the offer. A block of a task isn't
  told, as a replan moves it. It counts from when the tool gave the times: Jess can't tell whether you sent them.
- **Tests:** `tests/test_free_times.py` (a property test of the rules, everyone's hours and the days, across a clock
  change; the tool; told once, and not after an answer).

## What the Week reads

From Jess's copy of your calendars alone: nothing here is asked of Google, nor written
([features §7, §19b](../spec/features/03-planning-and-time.md)).

- **A block's place** (`place.py`): `GET /api/blocks/{id}/place` says why it is there, as the run that placed it said,
  while it is where that run put it; the open tasks it waits for and those that wait for it; and up to three other times
  it `fits`.
  - Those are free, before its due date, clear of what it comes before and after, and within your rules, on different
    days when that is possible.
  - When there is none, the one that only a limit or a break is against.
  - No times for a block in a week that isn't planned, one that is over, or while a calendar can't be read or a rule in
    your own words has no answer kept for the week: nothing is asked of one here.
- **The days** (`days.py`): `GET /api/plan/days?first=…&last=…`, for up to 100 days, gives each day's windows, as
  moments over clock changes, and `spare_minutes`: from now on, the free time in any window, and no more than the daily
  limits on everything leave for work with the breaks it earns, nor, on
  [a day you travel](trips.md#what-a-trip-changes-in-your-plan), than its own limit leaves for tasks. None for a day
  that is over or has no window, and while a calendar can't be read. `off` says
  [which spaces are off](time-off.md#api) that day, and why.
- **What was displaced** (`displaced.py`): `displaced` in `GET /api/plan` has the blocks Jess moved since the last
  replan because an appointment came on them, with that appointment's title and the change set to undo. It leaves once
  undone, once one of the blocks changed again, or once they began.
- **Also in `GET /api/plan`** (`view.py`): once a plan is undone, what didn't fit is that of the plan before; the
  [days over your limit](scheduling.md#days-longer-than-your-limit), as the blocks are now; `to_plan`, how many tasks
  with a length have no time yet; `titles`, those of what `did_not_fit` waits for. A run says whether it was `undone`.
- **Tests:** `tests/test_week_plan.py`.

## A day

What [Today](web-today.md#today) shows ([features §19b](../spec/features/09-views-and-channels.md)):
`jess/commands/day/`, `jess/api/day.py`.

- **`GET /api/days/{day}?zone=Europe/Brussels`:** the day from its midnight to the next in the zone you are in, so 23 or
  25 hours when the clocks change: the events and calendars as in
  [`/api/calendar/events`](calendars.md#the-calendar-copy), the trips that touch it, the tasks planned in it, what is
  free in your windows, and [which spaces are off](time-off.md#api) (`off`). It asks Google nothing.
- **Tasks:** one entry per planned block, at times or on the day alone. Finishing a task early deletes its blocks to
  come, so the change sets that finished one that day say which were there (`finished.py`): it stays in the day, done,
  with `finished_by`, the change set to undo. A repeating task is done for the times up to then.
- **`free`** is null when it isn't known: no windows, no home time zone, or a calendar that can't be read.
- **`POST /api/days/{day}/tasks`** (`day.add`): a new item and a block on that day with no time, in one change set. A
  replan never moves such a block.
- **Tests:** `tests/test_day.py` (finished early and undone, a repeating task, both clock changes, an event over
  midnight, a calendar that can't be read).
