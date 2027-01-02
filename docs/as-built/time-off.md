# Time off

Being off is an event in your calendar, for one space or several
([features §7b](../spec/features/03-planning-and-time.md), [tech §3.11](../spec/technical/03-time.md), D206, D209;
migrations 0134, 0138 and 0141; `jess/commands/time_off/`). Nothing of a space that is off is planned in it, but for
what [rules you confirmed](#what-is-still-fine) let through, and what is about it
[waits until you are back](#what-waits-while-you-are-off).

**Not built yet** (M17): the screens, but for its [bands in the Week](web-plan.md#the-week).

## Where a period comes from

Each row of `time_off` ties a space to an event, by the calendar's and the event's ids at Google. An event may be for
several spaces. A row whose calendar is no longer connected says nothing. Removing a space ends its time off. An out of
office on an account that moved to another space is then time off in that one, from the next sync.

- **An out of office** on the main calendar of an account, for the account's space. It counts when it covers all the
  work windows (the windows marked as for work) of at least one of its days, or the whole of a day that has none. A
  shorter one is only busy time.
- **An ordinary event that looks like time off**, asked about once (below).
- **Asked in a chat:** the tool `time_off_add` writes the event and its row ([effects](effects.md#time-off)). What is
  fine meanwhile is kept only in words you wrote in that chat: it is read back as yours.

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

## The automatic reply

When you take time off in a chat, Jess offers to turn on [Gmail's automatic reply](effects.md#the-automatic-reply) for
those days. When that time off moves or ends, a card asks to change the reply or turn it off.

## What is planned

`off.py` says when each space is off and why, from `time_off` and the public holidays. The planner reads it with the
calendars (`jess/commands/planning/rules.py`, `allowed.py`):

- **A space that is off** loses that time from where its tasks are allowed. Only the rules you confirmed for it, or your
  yes to one task at one time, give any of it back.
- **The other spaces** may also use the work windows of the space that is off, during that time. This widens the hours
  set for the space or for everything. Hours you set on an item, a project or a mode stay as they are. The daily limit
  holds.
- **Blocks already there** are in conflict, as with an appointment: they move by themselves between two replans, or a
  card asks. One you pinned stays and is reported.
- **Free times for a meeting** ([as built](days-and-week.md#free-times-for-a-meeting)) still avoid the whole event,
  whatever the space. A meeting of a space that is off for a public holiday gets no time on it either.
- **A calendar that can't be read**, a public holidays one included, stops planning, as ever.

## What is still fine

You say it in a chat, or with the days you take. It becomes typed rules (`rules.TimeOffRules`), which you confirm.

- **One typed call** of the planning model turns your words into rules (`understanding.py`). In a chat it is a run
  apart, told only the words you wrote there, the rules so far and your routines' names.
- **What no rule says** comes back word for word. The chat then asks you and raises no card. When Jess proposes by
  itself, the card shows those words.
- **The card** `time_off.rules` (`jess/commands/proposals/time_off.py`) has the rules in code's words (`saying.py`), all
  of them: at most 4 of each sort, and 5 routines each way.
- **Three days** are beside it (`jess/commands/planning/off_days.py`): the day before, a typical one and the day you are
  back. The planner itself makes them as if you had said yes, and writes nothing. Days beyond the weeks planned are
  planned as of that day, without what is planned before. If a calendar can't be read that far, no card is raised.
- **Before the yes, and after a no,** the time stays fully off, or keeps the rules it had. The yes,
  `time_off.keep_rules`, is only yours, and is refused when the rules changed since the card. Saying something else
  makes a new version of the card. The yes has undo.
- **Spaces off on the same days** share a card when their words are the same.

**Proposed by itself** (`offering.py`, run `time_off.rules_run`), after a sync, for time off in the next 90 days without
rules: those of the words you gave with the days, or a copy of the last ones. The last ones are those of the space's
most recent period with a similar title (most of the words, numbers aside), or else of its most recent one.
`time_off_offers` keeps it to once for each period; a run that fails is tried again 6 hours later, 3 times at most.

**What the planner does with them** (`fine.py`, `jess/commands/planning/allowed.py`):

- **An allowed window** opens its hours to the space's tasks of its modes, if their whole length is known and within its
  longest task. It needs no work window of yours. Hours set on the item, its project or its mode still hold.
- **Its minutes a day** are a limit nothing breaks, for each window and day. A task left out for it alone has the reason
  `full`, as the limit is none of your scheduling rules.
- **Blocked hours** win over an allowed window.
- **Several periods at once:** a time is open when all of them open it. Your rules also decide for a public holiday
  inside the period.

**In a chat:** `time_off_read` lists your time off with its rules and its event, which `event_move` and `event_cancel`
move or end. `time_off_propose_rules` raises the card, only with words you wrote there.

## What may ask

A task that would miss its due date, of a kind your rules name ("client calls"), may ask for a time while you are off.

- **Code picks the tasks** (`jess/commands/planning/in_time_off.py`): of the kind's modes, of priority urgent if the
  kind needs it, with no time before the due date.
- **Whether its title is of that kind** is one typed call of the cheap model (`asks.py`, run `time_off.kind_run`),
  answered once for each title and kind and kept in `time_off_asks`. One that fails is asked again by the first daily
  check at least 6 hours later, 3 times at most. Without a yes from it, nothing asks. All it can do is raise the card.
- **The time** is one block, in a window of yours and at least an hour from now.
- **One card**, a `plan.moves`, says "… only fits during your time off", with that time. It expires when the time
  off starts, or, once it has started, shortly before the time asked for. No answer keeps your time off, and so does a
  no: neither is asked again.
- **Your yes** places the task and keeps that task and time in `time_off_yeses`, with one undo. It opens nothing else.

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
  (`routines/leaving_out.py`), and a part of your own is told which those are, in a chat too.
- **The reviews**, while open, leave out that space: its goals, objectives, questions and suggestions. A goal of its
  whose year is over doesn't end with the goals review, but in the next one. With everything off, a review you open
  yourself is whole.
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
| `GET /api/days/{day}`, `GET /api/plan/days` | `off`: the spaces that are off that day, each with why (`time_off` or `holiday`), its title, its times and its events in the calendar copy (`event_ids`), one for each account that has it |

A holiday's name is someone else's words, as Google's shared calendar gives it. So the tool `days_read` gives `off`
without titles, and the names `holidays_read` gives are [marked and taint the run](outside-words.md).

The time left in a day leaves out only what every space is off from.

**Tests:** `tests/test_time_off.py` (the calendar and the plan, with the invariant that nothing is let into time off but
by its confirmed rules or a yes to that very task), `tests/test_time_off_rules.py` (from your words to the plan, and
what may ask), `tests/test_time_off_found.py` (the card, with the security test on titles),
`tests/test_time_off_asked.py` (the chat), `tests/test_while_off.py` (the brief, the morning you are back, and that
nothing is sent without your yes), `tests/test_notification_gate.py` (what may reach you) and `tests/test_holidays.py`.
