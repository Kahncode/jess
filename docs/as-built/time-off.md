# Time off

Being off is an event in your calendar, for one space or several
([features §7b](../spec/features/03-planning-and-time.md), [tech §3.11](../spec/technical/03-time.md), D206, D209;
migrations 0134 and 0137; `jess/commands/time_off/`). Nothing of a space that is off is planned in it, and what is about
it [waits until you are back](#what-waits-while-you-are-off).

**Not built yet** (M17): how you give and confirm the rules in your words, what they let be planned, Gmail's automatic
reply, and the screens. `time_off` has the columns for your words, the typed rules (`rules.TimeOffRules`) and whether
they are confirmed. Once confirmed, what they say of routines and notifications counts; until then the period is fully
off. The planner reads none of them.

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

A period that ends before its time once it has begun, as its event was deleted or cut short, keeps its row with
`ended_at`: you are back from then on. One that had not begun is deleted. An event that comes back goes on.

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

## What waits while you are off

Time off alone: a public holiday holds nothing (D209). `away.py` reads the periods with their rules. Something is held
when **every space it is about is off** and none of them lets it through. What is about no space is about them all.

What a card is about comes from the ids code kept with it (`about.py`), never from its words: its item, else the space
it names, else the accounts, events, emails, reminders and routines it names.

- **Routines** (`jess/commands/routines/away.py`): every routine made of parts brings you something, so it doesn't run
  while its space (`routines.set_space`), or everything for one with none, is off. Those registered in code are quiet
  and go on: mail is sorted, calendars are read. The rules may name one that goes on, or another that pauses. The times
  passed over are [never caught up](time-engine.md#automations) and are on no missed card. `/api/automations` says
  `paused` with `by: time_off`, until when.
- **What the others show:** the built-in parts of a brief or a wrap leave out the rows about a space that is off
  (`routines/leaving_out.py`), and a part of your own is told which those are.
- **Notifications:** the second step of [the gate](notifications.md#the-gate). By default, only failures and the
  reminders you asked for come through. Confirmed rules give their own list in place of that one.
- **Cards** (`jess/commands/decisions/while_off.py`): the times Jess set by itself (`DecisionKind.own_times`) move to
  the end of the first day you are back, when the card is raised or your time off changes. A deadline of the world
  stays: the card expires then, and an approval with it counts as no.
- **Sending** (`sending.py`): an effect that reaches someone else asks first, whatever a trust rule allows. Only a run
  that answers a message of yours isn't held: you are there.
- **Invitations** are left as they are, for the [return briefing](brief-and-wrap.md#the-return-briefing).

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
`tests/test_time_off_asked.py` (the chat), `tests/test_while_off.py` (the brief, the morning you are back, and that
nothing is sent without your yes), `tests/test_notification_gate.py` (what may reach you) and `tests/test_holidays.py`.
