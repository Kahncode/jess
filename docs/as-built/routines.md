# Routines

The routines made of parts, whose parts, order, days and time are yours
([features §10](../spec/features/05-routines-and-daily-work.md); `jess/commands/routines/`, `jess/chat/routines.py`,
`jess/tools/routines.py`, `jess/api/routines.py`), changed on [its page in Automations](web-brain.md#a-routines-page).
The parts built in are those of [the morning brief, the evening wrap and the return briefing](brief-and-wrap.md), of the
[weekly review](weekly-review.md) and of the [goals review](goals-review.md). Tests use parts of their own
(`tests/routine_desk.py`).

## A routine and its parts

- **Rows:** `made_routines` (its name, when it runs, whether you answer it) and `routine_parts` (its parts, in order,
  each on or off). A part is a built-in kind with its settings, or your own: a name, what you want in your words, and
  optionally a page of the brain to keep it on; or a script of the library or a skill, by its name, with its settings
  (migration 0110). One that names a script or a skill that isn't in use is refused (422 `not_in_use`), and says so once
  it isn't any more (`part_gone`). A skill that became [part of another](upkeep.md#skills) is read as the one left.
- **Commands:** `routines.add`, `routines.change` and `routines.remove`, each undone as a whole. A change gives the
  routine as it is from now on: a part with its `id` stays, one without is new, one left out goes. Undo brings a part
  back with its words and its place.
- **Built-in kinds** are registered in code, `register_part(PartKind(name, label, settings, rows, about, ...))`
  (`kinds.py`): a query, with typed settings, that gives rows (`PartRow`) or nothing, and in `about` what it shows, in a
  few words, for the routine's page. Each row says whether someone else may have written its words, and may have a note,
  times, a due date, what it opens, and the change set that Undo takes back.
- **Going through what is new** is built in (`jess/commands/going_through/in_routines.py`): `mail.go_through` and
  `documents.go_through` start [going through](sources.md) each conversation or file that came since the routine last
  ran, a week back at most and the last day the first time, or those that started it.
  - `most` is how many, 20 unless you say.
  - What each finds is on its own card.
  - What is new is what Jess read since then, whatever its date: an email that came just before a run and was read after
    it is in the next.
  - A document is [gone through by itself](sources.md) once read, so the part says which came.
  - A newsletter is left out, unless it started the run.
- **Going through the notes of the meetings that ended** is built in too, `meetings.go_through`:
  [after a meeting](after-meetings.md).
- **For the time engine**, one is named `routines.r<its id>` (`runs_as`). The time engine reads those from the database
  (`register_kept`, [the time engine](time-engine.md#time-engine)), so run now, skip, move, pause, spending limits and
  failure cards work by that name, at `/api/automations/routines/{name}`. One you add is off until its first run there
  worked. With every part off, it has no next time, not even one you moved by hand (that one is back once a part is on
  again, if it is still to come), and run now is refused (409 `nothing_in_it`).

## Those Jess ships

`shipped.py` says what each starts as, and it is yours to change from then on, as any:
[the morning brief and the evening wrap](brief-and-wrap.md), the
[return briefing](brief-and-wrap.md#the-return-briefing), the [weekly review](weekly-review.md) and the
[goals review](goals-review.md), whose runs have a script of their own (`runs_by`). A review also has a length,
`length_min`, kept in your calendar; one given to another routine is refused (422 `no_length`).

- **Added once,** off (`routines.ship`): with your first passkey, and on an instance set up before, from the worker's
  poll. `shipped` says which one it is, whatever its name and parts became. One you removed isn't added again.
- **On** when you keep the onboarding's card (`POST /api/routines/keep-shipped`), but for those turned off there
  (`off`), with no try first. Someone who finished the onboarding gets that card as something new.

## When it runs

`schedule.py` works it out from your windows, each time it is asked; a day is one where you are.

- **Follows your hours:** the start of the day's first window, the end of work, two hours before the last work window of
  the week ends, or the start of work on
  [the first work day of a quarter's last week](goals-review.md#which-quarter-and-when). A window is for work when its
  `work` says so: Work and Deep work, to start with, and any you turn "This is work" on for, in
  [the windows editor](web-plan.md#the-windows-editor). A day, or a week, without a work window ends with its last
  window. One without any window has no such time, so nothing runs.
- **At a time you set,** on days of the week, or on the first of those days in each month, or in the last week of each
  quarter.
- **When something happens:** see below. It then has no next time, and Automations lists it under "When something
  happens", with what starts it in words.
- **Its next wake moves** in the same change set that changed your windows, your time zone, [a trip](trips.md),
  your [time off](time-off.md) or the routine, an undo included (`following.py`, by `follow_tables` in
  `jess/commands/followers.py`). A time you moved by hand stays, one you skipped stays
  skipped, and one that ran today, this week or for this quarter, doesn't run again in
  it.
- **While you are off,** a routine about what is off [doesn't run](time-off.md#what-waits-while-you-are-off).

## Starting on what happens

`watching.py`, at each pass of the worker's loop, at least once a minute. It reads what Jess keeps of your mail, files
and calendars, never the providers.

- **New mail** (`events.py`): from anyone, but newsletters and machines, or only from someone, those included.
  - **A file added:** one you added to Jess, once it is read; not one a run made, nor one in Drive, nor the notes of a
    meeting that Jess found.
  - **A meeting that ended:** one of yours with another guest, once its calendar was read after its end, as it may have
    been made longer; in all your calendars or in one (`calendar_id`).
  - **A condition** ([the checks there are](time-engine.md#reminders-and-conditions), but for a moment that comes): each
    time it comes true, not when it is so already (`condition_events.py`).
- **Only with someone** (`who.py`): the people and companies of that name, by their email addresses; an address or its
  domain; the sender's name; or words of the meeting's title. **Only in a project:** the people it, or a task in it, is
  with.
- **Once:** `routine_watches` says from when each looks: the change set that turned it on, changed what starts it, or
  brought it back by an undo writes it (`follow_watches`). What it finds is in `routine_events`, once by routine and
  key, with the run that took it. So what happened during an outage is found when Jess is back, up to 30 days, and never
  twice. A pause, or a change of what starts it, looks from then on: nothing is caught up.
- **One run takes all that wait,** and those of a run that failed. Each try of one that isn't on yet takes the last
  there was, again if an earlier try took it, so that you see what it would give.
- **What started it** is what its parts are told first. Those words may be someone else's: the run is tainted from its
  start.

## A run

- **The script** (`running.py`) asks each part in turn, each in a savepoint of its own: one that fails is shown as
  failed, with the error's name, and the others go on. What each showed is kept in `routine_runs` and
  `routine_run_parts`, with the names and words of then, so an earlier run reads the same once the routine changed or is
  gone. The run fails only when every part did.
- **The first lines** (`word_run.py`, job `routines.word_run`): one typed answer of a model, one to four lines, from the
  rows alone, in a run of kind `model` with no tool. A date, a time, a number or an amount that no row says is refused
  (`facts.py`). Rows with someone else's words are checked and marked first ([other people's words](outside-words.md)).
  With no model, an error or a spending limit, `lines` stays empty and the rows are there.
- **In a routine you answer,** no model words the rows: it is read part by part.
- **One after the other** (`chaining.py`): your own parts, scripts and skills each take a run, queued as the one before
  ends. One that asks you something holds the others until you answer, and so does one whose
  [models all rest](models.md#models-and-costs), until it went on; one that failed doesn't; one you stopped stops
  them. One cut short with its process is found by the worker's loop. One whose script couldn't be mended runs again,
  alone, when you say **Try again** on [its card](learning.md#a-script-that-breaks) (`try_again`).
- **What came before** (`found.py`): each is given what started the run and what the parts before it gave: rows, a few
  lines, or what a script gave, typed. A chat gets it too, with each turn. Someone else's words in it are checked and
  marked, and taint the run.
- **A script** (`script_part.py`) runs in the sandbox as `scripts_run` runs it, with no model: a routine of one script
  makes no model call. It gets its settings, and what came before in `found` when its `Given` has a field of that name.
  What it gives is kept typed (`gave`) and shown by the names of its fields. Its question ends the run, and your answer
  goes on from there. One that breaks [is mended](learning.md#a-script-that-breaks) and goes on; when it can't be, the
  part fails and a card asks you. Left out, as you said there, the part gives nothing.
- **A skill** is read first, by code, so [its example is checked](skills.md#before-a-routine-or-an-effect-relies-on-one)
  and its use counts; then it is as a part of your own. If it can't be relied on, the part fails and says why.
- **A part of your own** (`part_run.py`, job `routines.part_run`) is an agent's run, trigger `routine_part`: your words
  are what it is asked, and it ends in a few lines. A question ends it, and your answer starts it again from there, as
  any run nobody watches ([questions](chat.md#questions)).
- **In a routine you answer,** it is a chat instead, made when you open it
  (`POST /api/routines/runs/{run_id}/parts/{part_id}/chat`), and the same one each time after, a restart of Jess
  included. It opens with the part's name. That isn't a message of yours: no fact is "you said" by it, and it allows no
  effect. Your words for the part are in the stable part of its prompt.

## Trying a part

`POST /api/routines/parts/try` takes a part of your own that isn't saved, and `GET /api/routines/parts/tries/{run_id}`
says what it gives (`trying.py`, job `routines.try_run`, trigger `part_try`, migration 0090). It is an agent's run with
only the tools that read, named one by one in `jess/tools/grants.py`: it keeps, changes, asks and sends nothing. It is
refused for its page as saving it would be. What it costs counts.

## Asked for in a chat

"Every evening, go through my mail": `routines_propose` asks with one card, which says when it runs, its parts whole,
and what still asks you.

- A script or a skill it needs is written first, by [its own tools](scripts.md#the-tools).
- Your yes adds it, off (`asked`), and runs it once.
- When that run and all its parts ended, a card shows what each gave (`routines.first_run`, `first_run.py`): **Turn it
  on**, or **Not yet**.
- Run it again from Automations, and a new card comes. One you add in the app goes on by itself once its first run
  worked.
- A routine [from an import](imports.md#jobs-scripts-and-skills) is as one you asked for.
- While a part of it that is on names a script or a skill that isn't in use, no routine can be tried or turned on (409
  `part_not_ready`).

## What a part may do

- **Its tools** are a chat's, but for those only a chat has, such as `routines_propose` and
  [handing work over](chat.md#work-in-the-background), and with `routine_keep`
  ([the table of runs](runs.md#the-table-of-runs)). What it read from someone else changes nothing outside Jess, and
  reaches nobody, without a card.
- **No run changes a routine.** In a chat that isn't a part of one, `routines_propose` asks with a card that shows all
  that changes, a part's words in full. Your yes makes it (`proposals.change_routine`), only while the routine is as it
  was when Jess asked. A change too long for a card is refused (`too_long_to_show`), and so is one your yes couldn't
  make, such as an unknown kind or a page that isn't there: Jess is told, and no card is raised.

## On a page

`routine_keep` (`routines.keep`, `keeping.py`) keeps a text for the part whose run or chat it is; which page is never
the model's to say.

- **Marked parts:** `<!-- jess: how the week felt -->` and `<!-- /jess -->`, each on a line of its own, mark a part of a
  page for Jess (`jess/commands/brain/marks.py`). On a page with any, a run writes between those lines only, whatever
  its tool: anything else is refused (403 `outside_the_marks`) and the file stays as it was. Keeping replaces what the
  part held.
- **On a page without marks,** a line is added to its history.
- **From a template,** each time or each week (Monday to Sunday) gets a copy beside it, `Journal 2026-12-25.md` or
  `Journal 2026-W52.md`, made when the first thing is kept. A run keeps the page it began: a chat you go on with the
  week after still writes on its own week's. A template needs a marked part (`no_place_marked`). The core facts page
  can't be one, nor be kept on.
- **After reading someone else's words,** what is kept ends with "(claimed by what I read for this, …)", so that whoever
  reads the page is tainted.

A routine is a check-in: its next time is what [a decision waits for](notifications.md#the-gate), and when it has
something to show, you are told: that it is ready, or for the brief, the wrap and the send list,
[what it found](brief-and-wrap.md#what-they-say).

## API

`/api/routines`: the list, each with `usual_at`, the next time its own schedule gives, whatever was paused, skipped or
moved; `POST`, `PUT` and `DELETE` of one; `/parts`, the built-in kinds, each with what it is `about` and its settings as
JSON Schema; `/keep-shipped`, [the onboarding's card](brief-and-wrap.md#how-they-come); `/{id}/runs`, what its last runs
showed; `/runs/{run_id}`, one of them. Each part of a run has a state: `shown`, `nothing`, `failed`, `working`,
`waiting` (for your answer, with the card that asks as `decision_id`), `stopped` or `chat`.

## Tests

- `tests/test_routines.py` (a run, without a model, undo, every part off, a try, the next wake, the card)
- `tests/test_routine_schedule.py` (when it is next)
- `tests/test_routine_pages.py` (the marked parts, the copies, a chat after a restart)
- `tests/test_routine_chain.py` (scripts, skills, what each part is given, and a part whose script broke)
- `tests/test_routine_events.py` (each event, once, after an outage, a pause)
- `tests/test_routine_asked.py` (the card, the first run, an event that gives orders)
- `tests/test_routine_security.py` (someone else's words in a part)
- `tests/test_run_grants.py`
- `tests/test_run_table.py` (no run changes a routine).

What the brief, the wrap and the weekly review showed has [its screens](web-today.md), and
[a routine's page](web-brain.md#a-routines-page) makes and changes one by hand, from any part and any start but an
answer to one email and a task that gets a status other than done, which are asked for in a chat.

**Not yet:** the screen of what any other routine showed.
