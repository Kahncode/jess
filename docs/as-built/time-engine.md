# The time engine, as built

What happens at its own time, or when something comes true. How to add a routine, a wake or a condition:
[jobs, routines and wakes](../guides/jobs-and-wakes.md). The cards it raises:
[commands](commands.md#the-time-engines-cards-in-the-inbox).

## Time engine

Wakes, the worker's loop over them, and runs (tech §3.1; `jess/commands/runs/`, `jess/worker/wakes.py`,
`jess/db/time_models.py`).

- **Routines:** code registers each one with
  `register_routine(Routine(name=..., label=..., script=..., next_time=..., needs=..., sources=...))`: a script takes
  the run's session and returns an `Outcome`, one of the five results (`deliver`, `silent`, `progress`, `failed`,
  `needs_you`) and its output; `next_time(after)` gives the next time after a moment, or none.
  - A routine is off until a test-fire of it worked: `try_routine(session, name)` records a run and queues its job, and
    a run that ends with any result but `failed` turns it on (`routines.turn_on`, actor Jess), which writes the
    routine's row in `routines` and its wake at its next time.
  - The command refuses a routine without such a run, and a wake of a routine needs its row, so a routine never tried
    has no wake and never runs. Only the routines Jess ships need no try
    ([how they come](brief-and-wrap.md#how-they-come)).
  - Undoing it turns the routine off, its wake with it.
  - Routines kept in the database, each a row of yours, come from a finder:
    `register_kept(Kept(prefix=..., read=..., gone=...))`, for names that start with its prefix; [routines](routines.md)
    are.
  - `routine_named` and `every_routine` (`registry.py`) find both sorts.
  - Among Jess's own: the nightly backup ([local backups](backups.md#local-backups)),
    [the sorting of new mail](mail-sorting.md#the-routine), [the tidying of the brain](brain.md#kept-in-order) and
    [the upkeep of scripts and skills](upkeep.md).
- **Wakes:** `wakes` holds the next time each routine, open occurrence, reminder, condition and
  [task you do together](own-tasks.md#a-task-you-do-together) needs attention, and the run that claimed it while it
  runs. It is the engine's schedule, rewritten on every claim and run, so the command layer doesn't record it
  (`BOOKKEEPING_TABLES`); writing a wake that is due notifies `jess_wakes`, and so does lifting the update pause.
- **The loop:** beside the tick, the worker listens on `jess_wakes` and makes a pass at once, then whenever it is
  notified, or when the next wake is due, after at most 60 seconds.
  - A pass is one transaction, acting for the instance's one user: under the update pause, it claims nothing (it holds
    the job-starts lock as a job fetch does, then applies the pause); otherwise it marks the runs cut short interrupted,
    looks for [what starts a routine](routines.md#starting-on-what-happens), in a savepoint, so that a failure there
    holds no wake back, then claims the due wakes, up to 50 at once (`FOR UPDATE SKIP LOCKED`): each gets its run in
    `runs` and its `runs.run` job in the same transaction, so two workers or two passes never take one twice.
  - Then, in a transaction of its own, it looks after the [work chats handed over](chat.md#work-in-the-background): what
    was cut is told in its chat, and what waited for you goes on once its cards are settled. So does Jess's
    [work on a task](own-tasks.md), whose runs also start, or start again after a cut, there.
  - The look for [work to offer](work-offers.md#looking) comes after it, in a transaction of its own, so that a failure
    there holds no work back; so do, each in its own, the looks at the [numbers of goals](goals.md#read-by-a-script) and
    the goals to [propose a measure](goals.md#proposing-a-measure) for.
  - The [parts of a routine](routines.md#a-run) whose run was cut short go on there too. With `wait=False`, the worker
    makes one pass before it runs the jobs.
- **Runs:** each run of a routine's script records its kind (`script`), what started it (`wake` or `test_fire`), the
  routine, its job, and once it ends, its result and output (up to 100,000 characters).
  - The job runs the script in a savepoint of its transaction: the script's writes commit with its result, and a script
    that raises ends `failed` with its error as output, its writes rolled back. Then the wake moves to the routine's
    next time, or goes when it has none.
  - A run whose job ended without a result (interrupted through the admin API, or its worker gone) stays `running` until
    the next pass marks it `interrupted`, without a result, and makes its wake due again.
  - `jess_app` never deletes a run.
  - Conditions and reminders are wakes too ([below](#reminders-and-conditions)).
  - A pause, a skip or a move changes when it runs ([Automations](#automations)).
- **Late wakes** (tech §3.4; `jess/commands/runs/late.py`, `missed.py`): a routine's wake is late when it came due
  before the worker came up, or more than 5 minutes before it was claimed (an update's pause, a database outage).
  - Its time is then the latest of its times that has come, so a wake late for several of them is one catch-up.
  - Each routine declares its late limit (`Routine.late_limit`: always, the default; `LateLimit(within=...)`; or
    `LateLimit(until=time(12))`, until that time of day [where you are](trips.md)), which `routines.set_late_limit`
    changes per routine (minutes after its time, `always`, or `default`; `routines.late_limit_set` and `late_limit`).
  - Within it, the wake runs once, late, and its run keeps the time it was for (`runs.late_for`).
  - Past it, it never runs: its wake moves on to its next time, and a `missed` run (no job, its card in
    `runs.decision_id`) joins the one open `runs.missed` card, matter `runs.missed`, as a new version: "Missed while I
    was offline: the invoice check at 07:00." or "Missed 3 things while I was offline" with "From 06:10 to 10:20.", with
    Run it now and Skip it (Run them now and Skip them for several; `routines.run_missed` runs each of its routines that
    is still on, now: "Running the morning brief and the invoice check"; Skip says "Skipped. Both run again at their
    next time.").
  - It expires to skip when the first of its routines comes due again, at most a day after it was raised, and is due by
    then.
  - Occurrences of your tasks follow their series instead (D56), and reminders and conditions have no late limit (D57,
    [below](#reminders-and-conditions)).
- **Gentle restart** (tech §3.1): at most `worker.catch_ups_at_once` (3) late runs are running at once; the others wait,
  and start as runs end, each of which moves its wake and so wakes the loop. The wakes of routines that call a model
  (`Routine.calls_model`, from M6) are claimed only `worker.model_wakes_after_start_seconds` (120) after the worker came
  up.
- **Before the script** (`jess/commands/runs/policy.py`): the preflight checks the routine's script is still in Jess and
  each of its `needs`, failing closed: one missing ends the run `blocked`, with what is missing as output and no result.
  - Then a run from its wake whose routine uses a [skill that went wrong twice in a row](skills.md#when-it-goes-wrong)
    ends `blocked`, and asks you first. Then one whose routine has `sources`, each with a change marker, all unchanged
    since its last run (which worked, or was skipped), ends `skipped` without running the script.
  - Each run that wasn't blocked keeps its sources' markers, hashed (`runs.sources_digest`, none when one can't tell).
- **Retries:** a failed run from its wake moves its wake to 30 s, 1 min, 5 min, 15 min, then 60 min after it ends, by
  how many failed in a row, never later than the routine's next time; from the sixth, to its next time. A blocked or
  skipped run waits for its next time. A failed run keeps its signature (`runs.signature`): its output without UUIDs,
  hexadecimal ids and numbers, hashed; for a routine with its own `failure_card`, its name instead, so all its failures
  are one.
- **Cards** (`jess/commands/runs/alerts.py`, `cards.py`; for runs from a wake only, never a test-fire): each failed run
  goes to Activity as a failure.
  - The second failure in a row of one signature raises a `runs.failed` card, matter
    `runs.failed:<routine>:<signature>`: "The invoice check failed twice. I'll try again at 14:00." (the time where you
    are), due by its next try, with Try it now (`routines.run_now`: the wake due now, and `routines.run_now_at` set;
    "Trying the invoice check now") and Stop reminding me ("I won't remind you about this until it works, or fails
    another way.").
  - While it is open, `runs.remind_failure` rewrites it once a day: "The invoice check has failed since Mon 14/12."
  - Stopped or dismissed, nothing more for that incident; after Try it now, the next failure raises it again, "failed
    again".
  - A run that doesn't fail, or fails with another signature, closes the routine's other failure cards
    (`routines.close_cards`, "… works again").
  - A blocked run raises a `runs.blocked` card at once, a `needs_you` run a `runs.needs_you` card with its output: each
    once per thing, open across later runs until one delivers or makes progress.
  - A routine's `failure_card` (`registry.py`) writes the card in its own words and answers instead: the backups'
    [copy to the bucket](backups.md#the-copy-in-your-bucket) has one.
  - The look of `runs.blocked` and `runs.needs_you` in the Inbox is a question's for now; notifications are M11.

## Repeating series

How items repeat (features §3, tech §3.2, §3.10, D55, D56; `jess/commands/series/`, `jess/db/series_models.py`).

- **Series:** an item repeats on a schedule (an RFC 5545 RRULE without its start or time, such as
  `FREQ=YEARLY;INTERVAL=2`, from a date) or some time after it was last done (every so many days, weeks, months or
  years).
  - A schedule has a list of local times, up to 24 (`series.times`; none: sometime that day), an interval one at most.
    Each has a time-zone mode: fixed, in its own zone, or follows me, [the time zone you are in](trips.md) (home's, or
    the device's while none is set), refused as `no_time_zone` when neither is known.
  - A schedule also says what a missed one does: `still_needed` (the default) or `skip`. One active series per item;
    stopping it (`series.stop`) deletes its open occurrences and keeps the rest as history.
  - Changing it (`series.set` again) replaces the open occurrences still to come; `changing.py` keeps the others, and
    has one of today whose time is gone stand for a new time of the day, so it isn't asked for twice.
- **Rules** (`rules.py`, on `python-dateutil`): only `FREQ` (daily to yearly), `INTERVAL`, `BYDAY`, `BYMONTHDAY`,
  `BYMONTH`, `BYSETPOS`, `COUNT`, `UNTIL` (a date) and `WKST`.
  - A day of the month a month doesn't have falls on its last day: the rule is computed as
    `BYMONTHDAY=28,…,31;BYSETPOS=-1`, month by month for a yearly one, `BYSETPOS` with such a day is refused, and so are
    `BYMONTHDAY` on a daily or weekly rule and an `INTERVAL` or `COUNT` under 1. Its `COUNT` counts each time of a day.
  - `GET /api/items/{id}/repeat/times` gives the next two times of a schedule before it is saved, fewer when it ends
    before: the ones setting it would create, so without those already done, skipped, moved to the past, or still open
    past their own time.
  - A local time in a summer-time gap moves forward by the gap; one that happens twice is the first; two of one day at
    the same moment stay two occurrences.
- **Occurrences:** each has the day and time its series gave it, which tell it apart (`scheduled_on`, `scheduled_time`),
  its due day and time and that moment in UTC, a window (earliest, ideal, latest), a status (`open`, `done`, `missed`,
  `skipped`) and its exception (`moved`, `changed`).
  - A schedule has them created 4 weeks ahead and always its next one; setting or changing it creates none before now.
    After it was last done, there is one, and ticking it creates the next, counted from the day it was done.
  - Ticking a repeating item (`items.complete`) finishes its oldest open occurrence, and the item stays.
- **Wakes:** each open occurrence is a wake (`wakes.occurrence_id`), written by a database trigger as the occurrence is,
  undo included. Claiming it queues `series.came` and deletes the wake; the job runs `series.advance` (actor system):
  the occurrences up to 4 weeks ahead, those since the last one included after an outage, and for `skip`, every open one
  earlier than the last that came becomes missed, the same day included. A still-needed one stays open, late.
- **Planned** by a [replan](replanning.md#replanning): the oldest open occurrence, from its earliest time, or the moment
  it is due when it has none, and due at its latest time, else at the end of its due day.
- **On a trip,** the open occurrences to come of a series that follows you
  [move to their local time there](trips.md#what-moves).

## Reminders and conditions

Reminders on any item, and the conditions they and follow-ups wake on (features §3, §8; tech §3.3, §3.4, D57;
`jess/commands/reminders/`, `jess/commands/conditions/`, `jess/db/reminder_models.py`).

- **Conditions:** a check registered in code (`register_check`: a name, a polling interval and a function returning
  `Checked(fire, state)`, and a later deadline if it moves it), with what it reads and a deadline.
  - The checks: `items.status` (an item's status changed to the one it waits for, `done` by default, or with none,
    changed at all; checked every minute) and `time.passed` (a moment came; checked at that moment),
    [two on a calendar event](#conditions-on-a-calendar-event) and
    [one on a thread of emails](mail-follow-ups.md#a-reply-arrived-on-this-thread).
  - `watch.script` looks at [a page or a connected app](watching.md), in a run of its own, as often as it was asked to
    (`every_min`), and may have no deadline.
  - Each condition keeps its check's last state in `condition_states` (at most 4,096 characters, the engine's own, not
    recorded), written with its first check when it is set; an unchanged state never fires again.
  - A condition that already holds, or a deadline or moment gone, is refused (`condition_met`, `in_the_past`). It fires
    once (`conditions.fire`, actor system), by its check or its deadline, whichever comes first, however late, and is
    checked no more.
- **Reminders:** `at` a moment, `before_due` (so many days before the due date, at a local time, 09:00 by default,
  [where you are](trips.md) or in a fixed series' own zone; refused as `no_due_date` on an item with none), or on a
  `condition` with its deadline.
  - Before a due date on a repeating item, it follows the item's oldest open occurrence and comes once per occurrence;
    otherwise once per local time, so a due date moved brings it again, and a trip doesn't.
  - Refused on an item done or dropped (`closed`). Each add, change or removal is a command with undo; removing one
    dismisses its open card.
  - What Jess says back is each reminder's `said`: "I'll remind you Thu 17/12 at 14:30.".
- **Follow-ups:** the `follow_up` preset, created with its `wake`, a condition with a deadline, written as a reminder on
  a condition (`items.create`); refused without one.
- **Wakes:** a condition's wake (`wakes.condition_id`) is written by a trigger while it hasn't fired, due at once when
  new; claiming it queues `conditions.check` and moves it to the next check (its interval, or sooner its moment or
  deadline).
  - A reminder's wake (`wakes.reminder_id`) is computed in the database (`jess_reminder_moment`,
    `jess_sync_reminder_wakes`, `jess/migrations/sql/0016_reminders.sql`) from the reminder, its item's due date, status
    and `jess_paused`, its oldest open occurrence, its condition, your time zone and your trips, by triggers on each, so
    every command and every undo moves it.
  - It is never due before the database's now, so one whose moment was set in the past comes at once. None while the
    item is done, dropped or Jess is paused on it: held, it comes when Jess is back on it.
  - Claiming it queues `reminders.came` and deletes it.
- **Cards:** `reminders.due`, one per reminder (matter `reminders.due:<id>`), raised again each time it comes: the
  item's name, why now ("You asked for 14:30.", "Book the room is done.", "You asked for Fri 18/12 at 09:00 at the
  latest."), due by that moment (Today in the Inbox), and Done, In an hour and Tomorrow.
  - Done finishes the item, or the occurrence it came for, only that one; In an hour (to the minute) and Tomorrow
    (09:00, where you are) set it again.
  - Finishing or dropping the item anywhere dismisses its open cards in the same change set
    (`jess/commands/reminders/closing.py`), and bringing it back or reopening it opens those again, never one you
    dismissed; finishing an occurrence dismisses the cards that came for it, and ends their In an hour or Tomorrow.
  - A reminder claimed more than 5 minutes after its wake was due, or on a condition that fired more than 5 minutes
    after its deadline, adds "I was offline until 16:05." (D57: no late limit, never a missed card), and keeps that
    moment in `reminders.late_until` (cleared when it arrives on time); once snoozed, it is for its new time and is late
    only by that.
- **Told:** a reminder that comes is a [notification](notifications.md), at night too.

## Conditions on a calendar event

Jess waits for an event to end or to change, and routines skip their run when no calendar did (tech §3.1, §3.3;
migration 0032; `jess/commands/calendars/event_checks.py`, `markers.py`, `jess/commands/conditions/event_*.py`,
`jess/db/calendar_reads.py`).

- **Set** as any condition, `{"kind": "events.ended" | "events.changed", "event_id": …}` with the event's id from
  `GET /api/calendar/events`. It is kept by the provider's ids (`account_id`, `calendar_id`, `event_id`), so an account
  removed and connected again goes on. An event that isn't in the copy is a 404, one that has ended `condition_met`.
  Both are checked every minute.
- **Only the copy is read, never Google,** and only while it can be relied on (`unread`): the calendar is there, neither
  it nor its account has a problem, and its last read is less than 5 minutes old. Otherwise the condition waits, and
  `waits.unread` says so in Automations and on the reminder. Its deadline holds: "You asked for 09:00 at the latest. I
  can't read the calendar of Dentist right now."
- **`events.ended`** fires once a read made after the event's end says that end: "Dentist has ended." Moved, it waits
  for the new end.
- **`events.changed`** fires when the time, place, title or status differs from the saved state, and says what: "Dentist
  moved to Thu 17/12 at 14:30 and is now at Rue Haute 5." A description, a guest or an answer isn't a change.
- **Cancelled or deleted**, either one fires: "Dentist was cancelled or deleted." Google doesn't tell the two apart, and
  an event moved to another calendar, or out of the 12 months the copy holds, looks the same. One that only grew older
  than the copy's 30 days wasn't deleted.
- **Jess's own writes** don't count as a change: those of `calendar_writes` since the saved state are followed one by
  one, each with what the event said before and after, so a change of yours between two of them still fires. An event
  Jess deleted leaves `events.changed` waiting, as an undo may bring it back. While a write is under way, both wait;
  once it is taken back or left, until a read made 10 minutes after that, however long after the write.
- **State** (`EventState`): the event as seen last, its version, Jess's last write in it, and once fired, why. Titles
  and places are cut to 100 characters, on one line and never a Markdown link, with a digest of the whole to compare.
- **Untrusted:** `waits` (`said`, `untrusted`, `unread`), in `GET /api/automations` and on a reminder's condition, marks
  an event's title that may be someone else's words.
- **The change marker** (`calendar_changes()` in a routine's `sources`): the calendars it reads, or all, each with
  `calendar_syncs.changes`, how many changes its reads found, without the events that only entered or left the copied
  period. The sync token isn't used (D81). None, so the routine runs, when one of them can't be relied on, or there is
  none.
- **Tests:** `tests/test_event_conditions.py` and `tests/test_calendar_markers.py`, with `tests/event_waiting.py`.

## Automations

Everything Jess does by itself, and stopping it (features §9; `jess/commands/automations.py`,
`jess/commands/runs/holds.py`, `pausing.py`, `jess/commands/conditions/pausing.py`, `jess/commands/pauses.py`,
`jess/api/automations.py`).

- **The list:** `GET /api/automations` gives every routine, registered in code or [made of parts](routines.md), every
  condition not fired yet, every follow-up on one (an open `follow_up` item's condition), every reminder you set on an
  open task that has something to come for, or is held by "Pause Jess here", and every
  [thread followed](mail-follow-ups.md) (`follow_id`).
  - Each has
    - its `kind` (`routine`, `condition`, `follow_up`, `reminder`),
    - its name in plain words,
    - its space (none for a routine that works for every space),
    - its `next_at` (past what holds it; a reminder on a condition, its deadline; none while running or paused until
      resumed),
    - its `last_result` (the last ended run's result, or its status: `skipped`, `blocked`, `interrupted`, `missed`,
      `stopped`),
    - its pause,
    - what a condition, or what is on one, waits for (`waits`: `said`, and whether it is
      [`untrusted` or `unread`](#conditions-on-a-calendar-event)),
    - a routine's last 10 runs and the last 10 [scripts that broke in it](learning.md#a-script-that-breaks) (`repairs`),
    - what starts one that no time does, in words (`starts_on`),
    - in `uses` the [scripts](scripts.md) and [skills](skills.md) in use that its parts name or its runs used.
  - Each is in one `group`, the first that fits: `running_now` (a run running), `paused` (itself, its space, its
    task or your time off), `failed` (its last run failed or was blocked), `not_on_yet`, `today` or `later` by its next
    time where you are, and `when_something_happens` (a condition with no time, or a routine that starts on an event).
  - Sorted by the groups in that order, then by next time.
  - Your own repeating tasks aren't in it.
- **Run now:** a routine that is on runs from its wake (`routines.run_now`), even while paused; one never on is
  test-fired, which turns it on once that run records a result other than `failed`, but for
  [one asked for in a chat](routines.md#asked-for-in-a-chat) (`Routine.after_try`), which a card turns on.
  - A test-fire changes nothing of yours, so it is only an entry in Activity ("Trying the invoice check once. It goes on
    if it works"), not undoable, and its answer has no change set.
  - A routine with nothing in it (`Routine.empty`), as one [made of parts](routines.md#a-routine-and-its-parts) with
    every part off, is refused (`nothing_in_it`).
- **Skip next and move next** (`routines.skip_next`, `routines.move_next`): kept on the routine's row (`skipped_at`;
  `moved_from` and `moved_to`), so undo brings the time back.
  - A skipped time is passed over when it comes.
  - A moved one runs at its new time, and the time after it is the one after the time it was moved from, so every other
    time stays; a move is refused to a time past, at or after the following time, or in a pause (`move_refused`).
  - The trigger `jess_routine_moved` moves the wake while not claimed, undo included.
  - Refused while it runs (`routine_running`), with no next time (`no_next_time`), or for a second skip still to come
    (`already_skipped`).
  - "Skipped the invoice check on Sun 20/12. Next: Sun 27/12", "Moved the next invoice check to Sat 19/12 10:00. The
    others stay".
- **Pause** until a day (until it starts where you are; a day not after today is refused, `in_the_past`) or until
  resumed: a routine (`routines.pause`, `routines.resume`), a condition or follow-up (`conditions.pause`,
  `conditions.resume`; a reminder you set is refused, `reminder_always_comes`), or a whole space (`spaces.pause`,
  `spaces.resume`), which holds its routines (`routines.set_space` says which space a routine works for) and its
  follow-ups' conditions, while its reminders still come.
  - `paused` and `paused_until` on `routines`, `conditions` and `spaces`.
  - Each claim pass first moves a routine's due wake that a pause or a skip holds to its first time nothing holds, with
    no run and no missed card, and a paused condition's wake to its next check without checking it, so a resume before a
    time lets it run, and nothing a pause skipped is caught up.
  - A pause that ended while Jess was offline still passes over the times it covered.
  - [Time off](time-off.md#what-waits-while-you-are-off) holds a routine's wake in the same way (`Holds.time_off`).
  - "Personal is paused until Mon 04/01. Your reminders still come."
- **Not yet:** costs (M6), and changing an automation by talking (M6). The screen is in the
  [front end](web-brain.md#automations).
