# Projects and the Week, as built

What there is to do, and when. Part of the [front end](frontend.md).

## Projects

`web/src/routes/projects/`, from `plan-projects.js` and the item page's sources: every item of the user fetched once
(pages of 2,000) and followed live, then filtered and grouped in the browser, so a filter answers at once.

- The views, the app's own and yours, with their counts, and the filters, kept in the address with the item open:
  [Views](views.md).
- When each task is planned next, or "No time yet".
- The open tasks by their nearest project, with its progress and the line "Next:" (`next-step.tsx`:
  [its next step](next-step.md) and when, or on whom it waits; under a goal or a task with steps too, and on the page),
  the tasks on their own, then the goals; a ticked task stays where it is.
- Adding a task, project or goal from its name, Enter leaving the field ready for the next, also while the spaces still
  load: it is added once they arrive, and what could not be added is named, and comes back into the form unless another
  name is already there.
- `j`, `k`, `d` and Enter (its whole page, `/projects/<id>`).
- In the list, a repeating task's due day is its current time's, and the list follows its series and times live.
- Ticking a repeating task finishes its current time: the row is drawn done, then the next time takes its place.
- Each of these writes says its line in the voice's words, with Undo (`time-writes.ts`, `useWrite`'s `said`).
- On a phone, Views and Filter above the list, and the page in its place.
- Beside Add, List or [Timeline](#the-timeline), which keeps the view, its filters and the item open.
- Not yet: Talk, stopping a repeat from the page, and files.

## The timeline

`web/src/routes/projects/timeline/`, from `plan-timeline.js` (features §19b, D220), at `/projects/timeline`: what comes
after what, how far each can slip and what has no time yet, from [one read](scheduling.md#the-timeline). It only shows:
a time changes in the Week, a link on the item's page.

- **The chart** (`web/src/components/timeline.tsx`): a bar each from this week on, over 2 weeks by day, 5 weeks by week
  or 3 months by month; lines from what each comes after, how far it can slip, its due date as a hollow diamond at the
  day's end, and today. Something planned on a day alone is a filled diamond.
  - What is outside the days shown keeps its row, with its day at the edge.
  - Places are by the clock (`layout.ts`), so a day the clocks change on is as wide as the others.
- **Nearly no room** is one whole day at most, so less than two, or being late: amber on the bar, and said above the
  item open, with whose due date or held time it is.
- On a computer an item is always open beside the chart: the first one not done, until you choose another.
- **No time yet**, beside the item open: each with its project, what it waits for and when it is due, and a project with
  nothing in it, nor in the projects it holds. What was done before this week is left out.
  - A project with a time or a due date has its heading on the chart, even with no item to draw under it.
- **On a phone,** each project's items in their order, without the scale; No time yet opens above them, and an item
  takes the page's place.
- **As a list:** the names are buttons in lists, each saying its times, what it waits for, its due date and its room to
  a screen reader (`words.ts`); the drawing is hidden from it. `j`, `k` and Enter go through all of them, those without
  a time too.
- The address holds the view with [its filters](views.md), the same as the list's, the scale (`?scale=`) and the item
  open. A view is kept and changed in the list or the week, not here.
- It follows the plan live, and is read again when the day changes.
- Not yet: time off and trips as bands (M17).
- Tests: `timeline.test.tsx`.

## The page of an item

The item page, beside the list or whole:

- Its state.
- The More menu (wait for someone, repeat, remind me, [do it this week](weekly-objectives.md#the-objectives-tab), choose
  a place, when it can happen, who it is with, [what blocks it](#what-blocks-it), add a subtask,
  [split it into steps](captures.md#splitting-a-big-task),
  move to another project or space, labels, set aside, finish, drop, and back again).
- Facts and their editing, notes in Markdown.
- The notes' conflict with both versions, kept on the device until one is chosen (`jess-notes-<id>`).
- Progress, tasks or subtasks, and the log with your comments.

Also on it:

- Under its buttons, [another agent of yours at work on it](agent-keys.md), until when and where to see it
  (`page/at-work.tsx`).
- Finishing with open items under it asks first.
- A project's page has what it cost, this month and so far, and the most it may cost a month; a task's shows what it
  cost once it did (`page/cost.tsx`).
- A trip's project shows the trip: its dates, place and where you stay, changed there
  ([as built](trips.md#on-screen)).
- **Progress and lengths** (`words.ts`): a project's bar goes by the time its tasks take, with the line of a backlog
  that grew; an ongoing one says what was done in the last week and month.
  - A task's length is the one planned, with yours when they differ: "45 min. You said 30 min", on its page, in the
    week's and the objective's panes, and beside a reminder.

### Repeating and reminders

- Repeating (`page/repeat-panel.tsx`, its rarer parts in `page/repeat-fields.tsx` and its times in
  `page/repeat-times-fields.tsx`, the words in `repeats.ts` and `repeat-times.ts`, the rule read and written in
  `repeat-rule.ts`): on a schedule, every so many days, weeks, months or years from a date and, once asked for, on
  chosen days of the week or the month, in chosen months, until a date or a number of times.
  - With what a missed one does and its times where you are or in one time zone, at one time of day, several, or every
    few hours between two.
  - Or some time after it was last done, at a time or not.
- A schedule's next times are said back before it is saved, from the server.
- A rule that says more than the form can reads "On a schedule", and the form warns that saving replaces it.
- A repeating item's Times, its open ones (a late one marked, each on a schedule with Move this one and Skip this one,
  several of one day under it) then its past ones (after it's done, by the day each was done and how late: "Done, 3
  months after it was due").
- Its Repeats, If missed and Last done facts, and its state from its current time.
- Remind me (`page/remind-panel.tsx`): Tomorrow 09:00, In an hour, A day before it's due, a day and time, or when
  another item is done with a latest date; its reminders to come in Jess on this task, a one-time one with Skip (which
  removes it).

### When it can happen

- When it can happen (`page/when-panel.tsx`, its data, words and draft in `when/`): the Can happen fact of every open
  task and project over the next four weeks, or the two sides that don't meet; and the form, a project's windows, days,
  weekly maximum and how strict, a task's windows and the other side's opening hours, in their time zone with yours
  beside when it differs.
- What is inherited says where it comes from, and what is the item's own has a way back to it.
- The hours of a place say they count for every task there; those of the task's kind of work are shown, and not changed
  here. A task's days appear only when it has its own.
- When a project's hours and weekly maximum differ in strictness, none is pressed, and each keeps its own until you
  choose one for both.
- All of it saves at once, with one Undo.

### Jess on it

`page/jess-part.tsx`, `page/jess-steps.ts`, from `plan-item-2-page.js`, [as built](own-tasks.md): on an open task,
project or goal, what Jess is at now, or what holds it, then what comes next, each with Skip: a reminder is removed,
chasing who you wait on comes a week later, and a repeating task of its own skips that time.

- "Pause Jess here" shows since when and what is on hold; "I'll do it" and "Give it to Jess" change who has it, with
  Undo.
- "What I made" is the last note of its work.
- The page follows the table `item_work`, so it shows Jess starting, asking and ending without a reload.
- Tests: `jess-part.test.tsx`, and the journey `web/e2e/work.spec.ts`.

### Who a task is with

`page/people-panel.tsx`, `page/no-time.tsx`, from `plan-item-1-with.js`, D140: in its More menu, its people with their
hours, adding one you know or someone new, removing one, and whether it is planned when they can be reached, saved at
once with one Undo.

- Someone new is added at once, with an Undo of their own.
- When their hours don't meet, or don't meet yours, a card on the page says so with each one's hours: Change who it's
  with, or Plan it anyway, which stops needing to reach them.
- Tests: `people-panel.test.tsx`, and the journey `web/e2e/people.spec.ts`.

### What blocks it

`page/blocked.tsx`, from `plan-item-1-blocked.js`, D220: "Blocked by" and "It blocks", near the end of the page, below
its notes and tasks. Each row leads to the other item's page, with its state and its time. Nothing shows when there is
neither.

- Edit, or Blocked by in the More menu of a task or a project, opens a field on each side: a part of a name, then Enter
  or Add. Each link is saved at once, with its Undo.
- It says how many it still waits for, and which item holds it when that is by what it is in. Jess's part names
  them too.
- A loop is refused in words, naming every item it goes through ([as built](commands.md#what-blocks-an-item)), also when
  a move to another project would make it (`page/refused.ts`).
- Tests: `blocked.test.tsx`.

### How a goal goes

`goals/`, from `plan-item-2-page.js`, [as built](goals.md): its state says "On track", "Reached", "No number yet",
"Behind: €900, and €1,500 by now" or, without a date, "At €900, with no date to reach it by", always in words beside the
dot.

- Progress has its number against its target, where it should be by now, and its chart once it has readings
  (`web/src/components/measure-chart.tsx`: an image named by a sentence, with the readings as a list for a screen
  reader).
- Add a reading takes a value and a day, today unless changed, for a measure that isn't counted from tasks.
- Its measure is among the facts, and changed there; the form says when another number starts its readings again.
- A goal with no number shows the Inbox's own question on its page while it is open, else Set a measure, or that its
  measure has no reading yet.
- What gets you there lists its key results, what repeats for it with how often it was done, and what serves it from
  elsewhere.
- The list shows each goal's number, how far along it is and "Behind".
- A goal is added with its date and, when opened, its measure, set right after it.
- Each change has Undo.
- Tests: `goals/goals.test.tsx`, `goals/chart.test.ts`, and the journey `web/e2e/goal.spec.ts`.

### Choosing a place

`web/src/routes/projects/page/place-panel.tsx`, from `plan-item-1-where.js` (features §3), from an open task's More menu
([as built](calendars.md#places)): what Google Maps finds, then home, a few places you used and your contacts.

- Without a key, or when nothing is found or Google fails, Use this address keeps what you typed, and the panel says
  why, with the way to the key; Enter always keeps it.
- The page's facts show it as Where.
- A place from Google Maps has the name and address it has now, asked when it is shown, with "Google Maps" beside them
  (`web/src/routes/projects/place-name.tsx`, here, in the panel's Yours and on a trip), or the words you typed when
  Google can't say.

## The Week

`web/src/routes/week/`, from `plan-week.js` and `plan-base.js` (features §19b, tech §5.1): seven days on a computer, one
on a phone, from the [calendar copy](calendars.md#the-calendar-copy), read a period at a time and followed live.

- Next, previous and Today by button, by `j`, `k` and `t`, and by swipe on a phone; the address holds the day and what
  is open (`?tab=&day=&open=`), so a reload or a link comes back to it.
- On a computer something is always open beside the week, what is on or comes next unless you choose; on a phone, only
  what you open, in a sheet over the day.
- The week starts on the locale's first day; days, hours and the line of now are by the clock you live by, home's and
  each trip's while it lasts ([how](trips.md#on-screen)), or the device's when no home time zone is set.
- Each day is laid out by its own clock, so a day the clocks change on keeps its hours in place (`arrange.ts`, tested
  with `TZ=America/New_York`). So does a day you change time zones: each event is drawn once, in order. Going west, the
  hours that come twice are drawn side by side.
- **Trips and time off are bands** across their days, above the whole days: "Lisbon trip, in Lisbon time", "Time off,
  Family days", "Public holiday, Christmas". Two on the same days are two bands.
  - Time off counts from 23 hours, the shortest whole day. What is shorter stays an event.
  - An event that is time off or a public holiday is its band alone, not drawn twice, whatever accounts have it. The
    days off are shaded.
  - The head of a day you leave or come back says "Travel day" in place of the time left.
  - On a phone, the strip of days marks them, a trip before time off, and the day's line has the trip with its zone.
  - A band opens its details beside the week (`trips/beside-week.tsx`), with the way to the trip's page.
- During a trip, an event's details give its time at home too.
- Whole days, and events of 24 hours or more, go across the top; events at the same time share the column's width. The
  grid shows 08:00 to 20:00, and more when something falls outside.
- Each event is in its calendar's color at Google; a declined one is left out.
- Jess's planned blocks are outlined; Done on an open one waits until its task is read, and says so when it can't be; a
  block not done or over yet, at the same time as a busy event, is marked with an icon and named in a notice.
- An event opens its details: when, where, the calendar and account, its description as plain text, and Open in Google,
  signed in as its account.
- An account or calendar that can't be read is named at the top, with Reconnect (as in
  [Connections](web-connections.md#connections)), and its events are dashed and say when they were last read; the blocks
  not done, from today on, are dashed and grey, as what is around them is unsure.
- A meeting with [notes](meeting-notes.md) has them in its details (`meeting-notes.tsx`): what it is about, what is open
  between you, each line with the email or the item it comes from, and who comes, with your last contact and a link to
  their page. Their words are plain text and only an `https` address is a link (`web/src/components/outside-link.tsx`).
- A period the copy doesn't cover says so.
- Its second tab is the week's [objectives](weekly-objectives.md#the-objectives-tab).
- The list's filters are over the week too, where what they don't find is [faded](views.md#in-the-week).
- Not yet: Talk it over (M6).

### The plan on the week

- **Replanning** (`week/plan/`, features §7, [as built](replanning.md#replanning)): Replan is on the weeks that are
  planned, off with the reason while a calendar can't be read. While it runs, wherever it was started, the button says
  so and the page stays usable.
  - Asked for here, its result opens: what moved, what is new, what went, what you changed in Google or put on something
    else, one Undo, and what didn't fit.
  - Started elsewhere, it opens only on a computer with nothing chosen; otherwise a line says the week is planned.
  - A week with no block offers Plan my week, when tasks wait for a time or nothing was ever planned: beside the week on
    a computer, in a line above each of its days on a phone.
- **What didn't fit:** a button with how many, then each task with why (people with no time in common are named, as on
  the task's page) and only the ways out it has; the same on an objective's pane. What you chose stays in the list, with
  Undo. "Another length" opens the task's page. On a phone, it takes the day's place, as what a replan did does.
- **A day over your limit** (`plan/over.ts`, `plan/over-notice.tsx`, D205): its head says "Overtime, 8 h 30", and a
  notice says why, by the task, its date and what it takes, on a phone on that day alone. "Keep it to 6 h"
  [plans again](replanning.md#replanning) with that day kept to the limit, and opens what moved, with Undo the plan. A
  limit that isn't the one of the whole day in time says "Overtime" alone. Test: `plan/over.test.tsx`.
- **A block open** (`block-pane.tsx`, `block-words.ts`): why it is there, up to three other times it fits, Another time,
  Done, Open page, and Unpin on one you moved, which the tack marks.
- **Moving** (`web/src/components/week-drag.ts`, `use-moving.ts`): a drag with the mouse, a press of 350 ms then a drag
  with a finger, or the arrows (up and down by 15 minutes, left and right by a day), all through the same function,
  `shifted`; keys pressed together are one move, and Escape gives it up. The block shows at its new time at once, and
  goes back with the reason when it is refused. `Formatter.moment` turns a place on a day into a moment, so a move is
  right on the days the clocks change.
- **Travel** (`trip-pane.tsx`): hatched, with how long each way takes, asked of Google Maps when the trip is opened, and
  another way for this trip alone.
- **Behind the week:** each window as a faint band, and each day's time left under its name.
- **Displaced and conflicts:** blocks an appointment pushed aside are told in one line with Undo, and their old place
  stays struck through as far as it is free. A pinned block isn't moved: it is marked as a conflict.
- **Tests:** `moving.test.tsx`, `plan/plan.test.tsx`, `plan/nothing.test.tsx`, `week.test.tsx`, `arrange.test.ts`.

## Schedule rules

`web/src/routes/settings/schedule-rules.tsx`, from `setup-rules.js` (features §7), at `/settings/schedule-rules`: your
windows, how full a day gets, getting around, and the rules.

- Every change saves at once, with Undo.
- [One in your own words](scheduling.md#rules-in-your-own-words) (`web/src/routes/rules/row.tsx`) is quoted, with a
  switch to follow it or not, how strict it is and Remove, and no form: what it says changes only through a card.
- **How full a day gets** says your usual day once some days told it (`GET /api/plan/learned`), and what is planned up
  to.
- **Rules** (`web/src/routes/rules/`): each row has what it applies to, its value, which opens its form, and how strict
  it is. A project's name opens its page, whose facts show the rules set on it. The three of D85 are shown apart and
  changed, not removed. A new one is for everything, a space, a kind of work or an open project.
- **Getting around** changes `travel_rules`; while there is no Google Maps key, it says a trip's time needs one, with
  the way to set it up.

### The windows editor

`web/src/routes/windows/`, from `jess-1-windows.js`, is the same in the onboarding.

- The week, or one day at a time on a phone, is `WindowsWeek` (`web/src/components/windows-week.tsx`).
- A drag moves a window and its lower edge resizes it, by half hours, no shorter than an hour.
- From the keyboard, the arrows move it, with Shift they change its end, Enter opens it and Delete removes it; keys
  pressed together are one change.
- Mouse, finger and keyboard share `moved` and `resized` of `web/src/lib/hours.ts`, so they draw the same week.
- **A window open** under the week has its name, its times to type, the days that have them, the switch "This is work"
  ([when work ends](routines.md#when-it-runs), and nothing else), its exceptions on dates, and Remove. A new window has
  the same switch, off to start with. Removing its last time removes the window; one a rule uses is refused, with why.
- **At the same time**, a shorter window is drawn over a longer one, whose name goes to its foot; when that would hide a
  name, they are side by side (`arrange`). The week shows 08:00 to 22:00, or more when a window is outside, or the whole
  day when you ask.
