# Windows, scheduling rules and the solver

When things may happen ([features §7](../spec/features/03-planning-and-time.md),
[tech §3.6](../spec/technical/03-time.md), [D85, D88 and D90](../spec/decisions/d051-d100.md); migrations 0034 and
0038): `jess/commands/scheduling/`, `jess/api/scheduling.py`.

- The [routes](routes.md#windows-rules-and-the-plan) and [commands](commands.md#time-and-the-plan) are listed with the
  backend's.
- The [solver](#the-solver) places tasks in time, for a [replan](replanning.md#replanning) and
  [between two of them](replanning.md#between-replans).
- [A day](days-and-week.md#a-day) puts together what is planned in it.
- The windows, rules and travel rules are changed in [Settings, Schedule rules](web-plan.md#schedule-rules); what one
  task or project says, on [its page](web-plan.md#when-it-can-happen).
- **Windows:** `windows`, a name and a time-zone mode (follows you, [on trips too](trips.md), or fixed in a zone), and
  whether it is for work (`work`, false unless given), with their hours in `time_ranges`: ranges of a weekday, and the
  hours of one date, which replace its weekday's (none: nothing that day). An end at `00:00` is the day's end; hours
  past midnight are two ranges. A window a rule uses isn't removed (409 `window_in_use`), and two never have the same
  name, whatever the case (409 `window_name_taken`).
- **Opening hours:** `opening_hours`, of a place (so of every item there), of one item, of a mode, or of
  [a person](people.md#when-they-can-be-reached), always in their own time zone, with the same ranges and dates.
  `GET /api/opening-hours` leaves out people's.
- **Rules:** `rules`, one row each, whichever page set it, so `GET /api/rules` lists them all.
  - A rule has a kind with typed parameters (`hours`, `gap`, `no_go`, `limit_day`, `limit_travel_day`, `limit_week`,
    `longest_task`, `preferred`, `longest_without_break`, `break_per_hour`, and `own_words` for
    [one in your own words](#rules-in-your-own-words)), a strength (`always`, `ask_first`, `when_possible`, the default)
    and what it applies to: a space, an item with everything under it, a mode, or everything.
  - The database checks the parameters of each kind too.
  - What it applies to has one rule at most of each kind but `no_go`, `preferred` and `limit_day` (409 `rule_exists`).
  - A rule keeps its kind and what it applies to: changing it takes parameters of the same kind (409 `other_kind`). Only
    one in your own words can be off (`is_on`; 409 `always_on` for the others).
  - A space's rules are removed, and brought back, with it.
- **An item's own:** `PUT /api/items/{id}/hours` sets its windows, days and weekly maximum in one change set, as its
  rules `hours` and `limit_week`; with nothing given, it follows what is above it again. Without a `strength`, each of
  the two rules keeps its own. With `theirs`, the same change sets or removes the opening hours: its place's when it has
  one, whose hours then replace the item's own, and else its own. Left out, they stay as they are.
- **Inheritance:** the nearest rule of the kind `hours` that says something wins: the item's, its mode's, those of what
  it is under from its parent up, its space's, then everything's. Windows and days are looked for apart. With no rule at
  all, an item may happen in any of your windows.
- **When it can happen:** `when_it_can_happen(session, item_ids, period)` of `can_happen.py`, the one place to read it.
  - It gives the moments in UTC where the windows, the days, and the opening hours of the item's place (its own while
    the place has none), of its mode and of each person it needs to reach meet, over clock changes, and the line in
    typed parts: the windows and days with the rule they come from, their hours, and the usual week in your time zone,
    without the exceptions.
  - When nothing is left, `unmet` names the two sides that don't meet, one of them several sides when only all together
    they never do, or none when the other has no time of its own in the period; `people` are those of them who are
    someone, with their hours.
  - The other rules, no-go times included, are for the solver to weigh.
  - `GET /api/items/{id}/can-happen` answers it for up to 366 days (422 `bad_period`), and 409 `no_time_zone` while no
    zone is known.
  - `above` gives the windows and days it would have if it said nothing itself.
  - `POST` to the same address answers it for hours not saved yet (`if_it_said`), and writes nothing: the form's "So it
    can happen".
- **Defaults:** `scheduling.start` writes them as rows with the user's first passkey: the windows Work, Deep work and
  Personal, the first two for work (which [routines](routines.md#when-it-runs) follow), the three rules of D85, and 2
  hours of tasks on [a day you travel](trips.md#what-a-trip-changes-in-your-plan). `starting.py` alone holds their
  values. Nothing else runs it.
- **Refusals:** bad ranges and parameters answer 422 with the `type` of what is wrong (`range_order`, `ranges_overlap`,
  `date_twice`, `no_hours`, `time_of_day`, `zone_of_fixed`, `one_limit`, `whole_range`, `one_scope`, or Pydantic's own).
- **Undo:** `windows`, `opening_hours` and `rules` have a `revision`, raised with each change of their hours or
  parameters, some of which are rows of their own. So once they changed again, an older change of them is refused with
  `changed_since`, rather than putting its rows back among the later ones.
- **Tests:** `tests/test_can_happen.py` (each level, both clock changes, a place in another time zone, the sides that
  don't meet, a task's own opening hours, setting one back, each rule keeping its strength),
  `tests/test_scheduling_rules.py` (the defaults changed and undone, an older change not undone over a later one,
  refusals, the one list).

## The solver

Places tasks in time ([features §7](../spec/features/03-planning-and-time.md),
[tech §3.6](../spec/technical/03-time.md), [D83 to D86, D91](../spec/decisions/d051-d100.md)): `jess/solver/`, on
OR-Tools CP-SAT. [Replanning](replanning.md#replanning) and [planning between replans](replanning.md#between-replans)
call it.

- **To plan:** `solve(week) -> Plan` of `jess.solver`, a pure function. import-linter keeps every other module of Jess
  out of the package ([backend guide](../guides/backend.md)). It takes a few seconds of processor time, so async code
  calls it in a thread.
- **What goes in** (`types.py`): the period and now; the tasks, each with what is left to do, its due date, priority,
  objective, what it waits for and the spans it is allowed; taken time, which counts as work when it is a meeting; the
  pinned blocks; the current plan; the rules; and the exceptions you allowed, each one rule for one task.
- **A task's `minutes`** include its pinned blocks still to come and the tasks under it (`part_of`): the solver takes
  both off and places the rest (`work.py`). A pinned task that can't be split and has none under it has nothing left to
  place: its block's length is the one you want.
- **Times are moments.** Whoever calls turns local hours into spans with `jess.commands.scheduling.spans`, over clock
  changes; the solver knows no time zone. `spans_of` joins days that touch: a daily limit needs one span for each day,
  or it is one limit for all of them.
- **`allowed` holds whatever the rules say.** Soft rules give way before a task is left out
  ([tech §3.6](../spec/technical/03-time.md)), your windows too, but for a
  [daily limit, which does for urgent work only](#days-longer-than-your-limit). With nothing narrower in `allowed` and
  no limit on the day, a full week goes into the night. `allowed` may go on after the period, up to the due date: the
  time there decides whether the task can wait for the next week. When it stops at the period's end, all the time up to
  the due date counts.
- **The rules** are those of the vocabulary: `Within` (hours, preferred times), `Outside` (no-go times), `Gap`, `Limit`
  (a day, an evening, a week), `LongestTask`, `LongestWithoutBreak`, `BreakPerHour`. No number of theirs is in the
  solver.
- **Breaks:** work follows on until a real break, as long as `LongestWithoutBreak` asks and as what was worked earned by
  `BreakPerHour`. The break earned is due when the longest work without a break is over; without that rule, after an
  hour, or after the block when it is longer. A limit that counts meetings counts the breaks that work earns too, at the
  rate of the strictest rule on everything.
- **The order of importance** (`importance.py`): what would miss its due date, overdue work included; then what can only
  be late; carried-over objectives; this week's; the rest by priority.
  [How far over a day's limit](#days-longer-than-your-limit) the plan goes has two places of its own among them. Within
  each, priority and slack. What more important work waits for comes with it, and is due early enough for it. Then the
  cost of the rules broken; how soon the urgent work is (overdue, urgent, or to start within a day); the blocks moved;
  and how soon everything is. No priority counts as medium.
- **Splitting:** parts of 30 minutes to about an hour, the current plan's blocks when they are what is left to do. When
  a plan leaves some of the task out, `fitting.py` cuts it again to the free time there is, no part under 30 minutes but
  the last little left, and keeps the cut if the plan is better: before the search and after it. Parts that touch are
  one block in the plan, and for the rules on the gap after a task, on the longest task and on the break for each hour
  of work. An objective with tasks under it gets blocks for the time beyond theirs, and they share its place in the
  order.
- **Travel** (`travel.py`, `travel_model.py`): a task may take time to get there and back, free of anything else. Two
  tasks said to be near each other (`Week.near`), one right after the other, share a trip: only the way between them is
  needed. So do the parts of one task.
- **Exceptions:** one, for one task, is enough where it is. A gap gives way beside that task's block, before or after
  it, and a rule on breaks for the whole stretch of work the block is in, also when the task isn't one the rule applies
  to. It costs more than a soft rule, so it is used only when needed.
- **How it searches:** a first plan at once, one task after the other (`first_plan.py`). Then CP-SAT plans one or two
  days of it again at a time, with some of the tasks left out (`neighbourhoods.py`, `model.py`, `breaks_model.py`),
  until nothing gets better or its time is up (`improve.py`). `score.py` judges every plan by the same rules, and only a
  better one is kept. So the plan is good, not proven the best.
- **Time and sameness:** the search counts CP-SAT's deterministic time, so the same week gives the same plan. 60 tasks
  take about 3 seconds on a developer's machine. A clock stops it at 4.5 seconds: only on a machine slow enough to reach
  that may two runs differ.
- **What comes out:** the blocks with why each is there, whether it is late and whether it stayed; the tasks not placed,
  each with its reason (`no_length`, `waits`, `not_allowed`, `busy`, `rules`, `full`) and `way_out`, the one firm rule
  that would make it fit and when, the rest of the plan as it is, also when the rule is between it and another planned
  task; the soft rules relaxed and the exceptions used; the spans over a limit for urgent work only, by how much and for
  which tasks (`over_limit`); and the pinned blocks on something else.
- **Tests:** `tests/test_solver_nevers.py` (property tests of all it never does, on random weeks and on crowded
  mornings, with the plan checked by `tests/solver_weeks.py` apart from the solver's code), `tests/test_solver.py` (the
  order, the reasons, both clock changes), `tests/test_solver_parts.py` (split tasks, gaps, breaks and limits),
  `tests/test_solver_limits.py` (who a day is longer for, and a property test that nothing else makes one longer),
  `tests/test_solver_weeks.py` (user C's week with invented tasks, planned and planned again, and a week of 60 tasks).

### Days longer than your limit

A daily limit that is "when possible" gives way for urgent work only
([features §7](../spec/features/03-planning-and-time.md), [D205](../spec/decisions/d201-d250.md)).

- **Which limits:** every rule of the kind `limit_day` or `limit_travel_day` with that strength, on everything or on
  some tasks, for a whole day or its evening, in time or in tasks (`Limit.only_for_urgent`, set by `rules.py`). One that
  is "ask first" or "always" holds as it says, and a weekly limit "when possible" gives way as any soft rule.
- **For whom** (`Rank.may_go_over`): what is urgent by its priority, overdue, or due too soon to wait for the next
  weeks, and what such work waits for. Any other task is never put over the limit: it is left out, with the reason
  `full`, or `rules` when it is longer than the limit by itself.
- **Only when it has to be.** What matters less makes room first. For a due date, a day gets longer only once everything
  that isn't due or overdue is left out, the objectives too. For what is urgent by its priority alone, once the work of
  a lower priority is, but beside the objectives, which come before it. Both come before the cost of the other soft
  rules, so due work goes to another day against a preference of yours before a day gets longer.
- **What a plan says:** `over_limit` in a run's result has each such day, the rule, by how much (`minutes`, or `tasks`;
  meetings and pinned blocks that were over it already count) and `because`, the tasks it is for, each with its due date
  and what was left to do of it (`minutes`, null in a plan kept without it). A day that meetings or pinned blocks alone
  make too long isn't in it, nor one you allowed an exception on.
- **The plan as it is now:** `GET /api/plan` and the tool `plan_read` work the days out again each time (`over.py`, with
  the solver's own count in `jess/solver/over.py`), from the blocks, meetings and limits there are, so a block that you
  or Jess moved since the last replan counts where it is. They have the days still to come, for tasks still to do, and
  null while a calendar can't be read. A block that has begun still counts as the plan's; one you pinned counts as a
  meeting does. Your rules in your own words aren't asked: none is about how long a day is.
- **"Keep it to my limit":** `POST /api/plan/days/{day}/keep-to-limit` is a replan with that day's limits held as if
  they were "always" (`plan_runs.keep_day`, `keep_to_limit` in `starting.py`).
  - What no longer fits has the ways out of any plan: next week or drop, or the card of a task planned late; another day
    may get longer for it.
  - The day is kept in `kept_days` (migration 0131) in the change set of the plan, so later replans keep to it, and one
    undo takes back both.
  - 409 `nothing_to_keep` for a day that isn't planned or is over, or with no such limit; `planning_now` while another
    run is under way.
- **Between replans,** a block that something came on goes over a day's limit only when its task is urgent, due in the
  weeks planned or overdue; any other with no time within it stays, and is reported. What a card offers, and a
  [free time for a meeting](days-and-week.md#free-times-for-a-meeting), may still be over one, as you say yes to it, but
  never on a day you keep to your limit.
- **Tests:** `tests/test_solver_limits.py`, `tests/test_over_the_limit.py` (the day and its reason, kept to the limit,
  undone; a block moved since, by you or by Jess).

## Rules in your own words

A rule no kind says ("no calls on Friday afternoons") is a script of [the library](scripts.md), and a row of `rules`
like the others, of the kind `own_words` (migration 0099): your words, the script and the version of it you said yes to.
[How to write one](../guides/scripts.md#a-planning-rule).

- **A rule there is comes first.** The chat's tools say so: `rules_propose_add` for what a kind says ("nothing before 9"
  is `no_go`), `rules_propose_own_words` only for the rest. The second is given to chats and to your own parts of
  routines alone, refuses words you didn't write in its chat, and a script that isn't a planning rule.
- **What a script may be** (`jess/library/ruling.py`, checked with every change to it): one file on `library.planning`,
  Pydantic and plain Python, with no tool, shared module, network, clock or chance.
- **What it takes and gives** (`jess/library/planning.py`, shipped beside it, no file of the library): whole weeks with
  your windows and calendars in local time, and one task; then the times allowed, refused, or rather not.
- **The card** (`proposals.own_rule`) has your words, how strict it is, and seven days of yours with what the rule
  changes, worked out by running it (`own_week.py`) and kept with the card. No card is raised for a rule that doesn't
  answer. Only the yes writes the rule (`rules.keep_own_words`, refused to any run).
- **The version is held.** A plan runs the script as it was when you said yes, read from the data repository by its id.
  One changed since is used only after another card, but for
  [the repair of one that broke](learning.md#a-script-that-breaks) (D189).
- **Before the solver** (`own_words.py`, `own_answers.py`): `gather` looks up each rule's answers for each task in
  `rule_answers`, by the digest of all that went in: the version, the days, windows, events and the task. What is
  missing is asked in one run of the sandbox, with no transaction open in a job, then all is read again. So a plan with
  nothing new for the rules starts no run. Answers go 30 days after a rule last added to them, and are asked for again
  if needed.
- **For the solver** they are `Within` and `Outside`, with the rule's strength, on the tasks they are about; rather not
  is always "when possible". Only what they say of the days planned counts, however far their times go. Each keeps the
  id of your rule, so a block's reason, an exception and a card name it.
- **One that doesn't answer** (10 seconds and 256 MB for each, `jess/library/programs/rules.py`) refuses the plan with
  `rule_unanswered`, whatever its strength (D171): the current plan stays, and Activity and the Week name the rule. Of
  an error, only its type and line are said: its message may quote an event. A free time for a meeting is refused too,
  and so is the answer to a card about the plan. Then [it is mended](learning.md#a-script-that-breaks), and what waited
  is planned.
- **In Schedule rules** it has its strength, on or off (`PATCH /api/rules/{id}` with `is_on`), and Remove. What it says
  changes only by the yes to another card, which takes the place of the rule (`instead_of`) and keeps what it applies
  to.
- **Tests:** `tests/test_own_rules.py` (from the words to the plan, the invariant that nothing applies before the yes,
  no second run, and rules that never end, take all memory or answer something else),
  `tests/test_planning_rule_scripts.py` (what a script may be, and the solver on random answers).

## The timeline

`GET /api/plan/timeline` ([features §19b](../spec/features/09-views-and-channels.md), D220) answers a project's
items, or those [the filter of every view](views.md) finds, over time, for [the timeline](web-plan.md#the-timeline):
`jess/commands/planning/timeline.py`. It changes nothing.

- **The items:** the open ones, those done in the last 7 days, and the projects they are in. Goals aren't there.
- **When** (`starts_at`, `ends_at`): from the first of its blocks of today or later to the last one; a day alone
  also has `on_date`. Null: no time yet; a block of a day gone by plans nothing.
  - While it waits, from then until the day to chase, or now once that has passed.
  - Once done, from its last block begun to when it was done.
  - Something with items under it and no time of its own has that of those not done.
- **`after`:** what it, or something it is in, comes after, each with whether it is done.
- **How far it can slip** (`latest`, `slack.py`, pure): the latest it can end before something is late, and whose due
  date or held time says so, worked out back from the end over every open item, those outside the filter too.
  - It ends by its own due date, by that of all it is in, and early enough for each item after it, which takes its
    planned time, or its [length](#what-is-learned) while it has none.
  - One after it may slip too, up to its own latest end. A pinned block, or one on a day alone, never moves: what comes
    before it ends by its start.
  - Null when no due date and no held time follows: nothing says when it has to end.
  - It counts time alone, not whether your windows and calendars leave room there: a replan does.
- **Tests:** `tests/test_slack.py` (a chain, two that meet, a blocker without a date, held times, what things are in),
  `tests/test_timeline.py`.

## What is learned

How long things take you, and how much you get done ([features §9c](../spec/features/04-delegation.md),
[tech §3.8, §3.9](../spec/technical/03-time.md), [D201, D202](../spec/decisions/d201-d250.md); migration 0129):
`jess/commands/pace/`. Statistics alone: no model is called.

- **When:** the routine `plan.learn` (`learning.py`), turned on with the daily check, each day at 03:30 UTC, before it.
  Turned off, it stays off, and plans go on with what was learned last.
- **What happened** is kept first (`keeping.py`, `happened.py`), the last 14 days anew each night, so what you say or
  undo a little later still counts:
  - `finished_tasks`: each task done, or occurrence of it, with its estimate as said, the planned time it had and how
    much of it was over when it was done, the wrap's answer, and how often its blocks were moved, resized, split,
    slipped, or taken by an event.
  - `day_times`: where each past day's time went: done, slipped, slipped with an event in its place, and the minutes of
    meetings, of which [time off](time-off.md) is none. A day your calendars don't tell stays as it was.
    A day some space was off, for time off or a public holiday, is noted as `off`: nothing is learned from it.
  - `block_changes`: each block you move or give another length, in Jess or in Google, written and undone with the
    change itself (`changes.py`). A shorter block of a task that can be split is a split: it says nothing of the task's
    length.
- **How long it took** (`ratios.py`): what you answered in the wrap, beside the time it had (30% more or less); else the
  length you gave its blocks; else its planned time up to when you ticked it, which counts half. A time that slipped was
  no work, but for the last one of a task ticked within a day. One ticked as it began tells nothing.
- **The ratios:** for everything, each mode, and each project in each mode, against the estimate as said, between a
  third and three. Each starts at 1, which counts as six tasks seen, and leans on the wider one without its own tasks
  (`leaning.py`). So one task, however late, makes the next ones at most a fifth longer. What is 8 weeks older counts
  half.
- **The length planned** is `Wanted.length`: the estimate by the ratio of its project in its mode, or of its mode, or of
  everything, to 5 minutes. `estimate_min` is never changed: `GET /api/items/{id}` has it, and `planned_min` beside it.
  A block whose length you set keeps it. What is learned after a task was planned is given to it by the next replan,
  never by a card, and doesn't keep it from [slipping](replanning.md#what-slipped).
- **How much gets done** (`amounts.py`): a day something of yours slipped on counts for what was done in it, by
  corrected length, with its meetings and breaks. What slipped because an event took its place is left out of it. A day
  all done counts only when it is more than was thought. Any day planned less than half full counts for less. It starts
  at the daily limit, which counts as six days, and is never over it nor under a quarter of it. What is 4 weeks older
  counts half. The same for each weekday, which leans on the others, and, by tasks alone, for each mode and each window.
- **In a plan** (`planning/capacity.py`): `gather` adds a limit for each day, and for a mode or a window on the days
  that hold more than it, as rules "when possible" that come from none of yours: so the result never lists them as
  relaxed, and no card offers an exception. The check of due dates after the weeks planned leaves them out, and keeps to
  your daily limit. Each is less a buffer, a quarter of how far apart the lengths were, 20% at most. With nothing
  learned there is none of them, and no daily limit on the whole day and everything means none either.
- **Days left out** of all that is learned: those noted as `off`, and those another part gives with a function it
  registers with `leave_out`, as [trips](trips.md#what-a-trip-changes-in-your-plan) do.
- **The API:** `GET /api/plan/learned` has the usual day, what it is planned up to, and each ratio, with how many days
  or tasks each rests on.
- **Tests:** `tests/test_pace.py` (ten weeks of writing that takes half as long again, one very late task, and property
  tests of the bounds), `tests/test_pace_plan.py` (from a block made longer to the next plan, an event in a task's
  place, a day filled up to what gets done).

**Not yet:** days of overtime left out of what is learned ([tech §3.9](../spec/technical/03-time.md)), and the
screens of what is learned.
