# Time off

Being off is an event in your calendar, for one space or several
([features §7b](../spec/features/03-planning-and-time.md), [tech §3.11](../spec/technical/03-time.md), D206, D209;
migration 0134; `jess/commands/time_off/`). Nothing of a space that is off is planned in it.

**Not built yet** (M17): rules in your words, what they let through, paused routines, held notifications, the return
briefing, and the screens. `time_off` has the columns for your words, the typed rules
(`rules.TimeOffRules`) and whether they are confirmed. Nothing reads the rules yet, so every period is fully off.

## Where a period comes from

Each row of `time_off` ties a space to an event, by the calendar's and the event's ids at Google. An event may be for
several spaces. A row whose calendar is no longer connected says nothing. Removing a space ends its time off. An out of
office on an account that moved to another space is then time off in that one, from the next sync.

- **An out of office** on the main calendar of an account, for the account's space. It counts when it covers all the
  work windows (the windows marked as for work) of at least one of its days, or the whole of a day that has none. A
  shorter one is only busy time.
- **An ordinary event that looks like time off**, asked about once (below).
- **Asked in a chat:** the tool `time_off_add` writes the event and its row ([effects](effects.md#time-off)).

**The event decides the dates** (`following.py`). Each time a calendar is read, its rows take the times of their events,
and a row ends when its event is gone, or when an out of office gets too short. A row written while the calendar was
being read waits for the next sync. The command, `time_off.follow`, has no undo: the event was changed in the calendar,
so it is changed back there.

## The question about an event

- **Code picks the candidates** (`candidates.py`): events you wrote, on a calendar you own in a personal account,
  lasting a whole day or more, not repeating, not a birthday, and not over.
- **One typed call** of the cheap model answers yes or no from the title alone (`looking.py`, run `time_off.look_run`).
  `time_off_looks` keeps each answer, so a title is asked about once. A call that fails is tried again 6 hours later, 3
  times at most.
- **The card** `time_off.found` (`found.py`) is written by code: off everything, off the account's space only, or just
  an event. It is raised once for each event, follows its dates while it is open, and closes when the event is gone or
  is time off already. Your answer applies to the event as it is then, with undo.
- All a title can change is whether the card is raised.

## The automatic reply

When you take time off in a chat, Jess offers to turn on [Gmail's automatic reply](effects.md#the-automatic-reply) for
those days. When that time off moves or ends, a card asks to change the reply or turn it off.

## What is planned

`off.py` says when each space is off and why, from `time_off` and the public holidays. The planner reads it with the
calendars (`jess/commands/planning/rules.py`, `allowed.py`):

- **A space that is off** loses that time from where its tasks are allowed. No rule or exception gives it back.
- **The other spaces** may also use the work windows of the space that is off, during that time. This widens the hours
  set for the space or for everything. Hours you set on an item, a project or a mode stay as they are. The daily limit
  holds.
- **Blocks already there** are in conflict, as with an appointment: they move by themselves between two replans, or a
  card asks. One you pinned stays and is reported.
- **Free times for a meeting** ([as built](days-and-week.md#free-times-for-a-meeting)) still avoid the whole event,
  whatever the space. A meeting of a space that is off for a public holiday gets no time on it either.
- **A calendar that can't be read**, a public holidays one included, stops planning, as ever.

## Public holidays

The whole-day events of the calendars Google shares for them, known by their id
(`…#holiday@group.v.calendar.google.com`), are days off work. They have no `time_off` row and change only what is
planned, free times for a meeting included (`holidays.py`, `respecting.py`).

- **For work** means every space not named "Personal": nothing else says whether a space is for work.
- **Each calendar counts** until you turn it off (`holiday_calendars`).
- **A holiday left out** is kept by its name and its calendar (`holidays_left_out`), so next year's is too.
- **A date you work** (`holidays_worked`) leaves out that date alone. In a chat or a routine's part, the tool
  `holidays_work` notes it, and `holidays_read` lists the holidays ahead.

## API

| Route | What it does |
| --- | --- |
| `GET /api/time-off/holidays` | The calendars with their holidays ahead, those left out, and the dates you work |
| `PUT /api/time-off/holidays/calendars` | Turns a calendar on or off |
| `PUT /api/time-off/holidays/names` | Leaves a holiday out for every year, or takes it back |
| `PUT /api/time-off/holidays/days/{day}` | Says whether you work on a holiday's date |
| `GET /api/days/{day}`, `GET /api/plan/days` | `off`: the spaces that are off that day, each with why (`time_off` or `holiday`), its title and its times |

A holiday's name is someone else's words, as Google's shared calendar gives it. So the tool `days_read` gives `off`
without titles, and the names `holidays_read` gives are [marked and taint the run](outside-words.md).

The time left in a day leaves out only what every space is off from.

**Tests:** `tests/test_time_off.py` (the calendar and the plan, with a property test that no time of a space is allowed
while it is off), `tests/test_time_off_found.py` (the card, with the security test on titles),
`tests/test_time_off_asked.py` (the chat) and `tests/test_holidays.py`.
