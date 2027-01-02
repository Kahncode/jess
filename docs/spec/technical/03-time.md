# Jess — Technical spec §3: Time engine and solver

Part of the technical spec; see [00-overview.md](00-overview.md) for the file map and glossary. `§n` = technical spec
section; [features §n] and [user-c §n] are explained in the [spec README](../README.md).

## 3. Time engine and solver (agreed, first pass)

### 3.1 Wakes
- **One `wakes` table:** each row is the next time something needs attention: a routine occurrence, a condition check, a
  nudge, a decide-by, a task you do together, a reminder.
- A loop in the worker claims due wakes (`FOR UPDATE SKIP LOCKED`), then sleeps until the next one (at most 60 s). When
  a nearer wake is inserted, Postgres `LISTEN/NOTIFY` wakes the loop at once. No cron jobs, no LLM heartbeat [features
  §8].
- **Claimed once:** claiming a wake records its run in `runs` (§2.4) and queues the run's job in the same transaction,
  so two workers or two passes of the loop can't both take it. While the update pause is on (§1.10), no wake is claimed.
- **A run that doesn't finish runs again.** A run interrupted by an update, a crash or a stopped worker never records a
  result: its wake becomes due again and follows §3.4. A run's database writes commit with its result, so they apply
  once; an effect outside Jess is never run twice: the side-effect journal (§1.5) marks one cut short as uncertain.
- **Each wake runs the lowest rung that works** [features §2]: a script, a script plus one narrow AI decision, or an
  agent run. It ends with a typed result: `deliver`, `silent`, `progress`, `failed`, `needs_you`. Every run, a script's
  included, is a row of `runs` with its result and output.
- **Registration:** a routine exists only once it's in the database and has been test-fired [user-c §4].
- **Preflight before any model call:** keys, connections, the routine's scripts and skills present. A failed preflight
  marks the routine blocked and raises one alert, not one per tick.
- **Skip when nothing changed:** an agent-rung routine whose sources all carry a change marker (Gmail history id, the
  count of changes each calendar's reads found, a condition's saved state) is skipped with no model call when every
  marker is unchanged and its last run succeeded (nod). Sources with no change marker can't use this skip.
- **Failure policy:**
  - Transient failures retry with backoff: 30 s → 1 min → 5 min → 15 min → 60 min (OpenClaw). After the last retry, the
    routine waits for its next time.
  - **One alert per incident:** failures are grouped by a normalised error signature; one alert per incident, raised
    when a second run in a row fails (a single failure that the retry fixes says nothing), a reminder once a day while
    it lasts, and silence once you acknowledge it, until a run succeeds or fails differently (Hermes). The alert is an
    Inbox card whose matter key is the signature (`decisions`, §2.4), and a failure notification (§3.12).
  - `needs_you` and blocked results **stay flagged** in the inbox across later quiet runs until a run reports progress
    or success.
- **After a restart:** late wakes follow §3.4; agent wakes start about 2 minutes after the worker is up, and only a few
  catch-ups run at once, so a nightly update doesn't trigger a burst of model calls.

### 3.2 Recurring series
- **Two kinds of series (D55):**
  - **On a schedule:** standard calendar recurrence rules (RFC 5545 RRULE, computed with `python-dateutil`, D58), stored
    with its local times and a time-zone mode (§3.10) so summer time and travel are handled correctly. The times said
    back before a rule is saved come from the same code as its occurrences, never from a second reading of the rule in
    the app.
  - **After it was last done:** an interval (days, weeks, months or years) counted from the date the last occurrence was
    done. At most one occurrence is open; the next is created when it's done.
- **Several times a day (D190):** a schedule has a list of local times, in order, up to 24; none means some time that
  day. It comes at each of them on every day of its rule. Every so many hours between two times is a way to type that
  list, not another kind of schedule. A rule's `COUNT` counts occurrences, not days. An interval has one time at most.
- **Which occurrence it is:** the day and the time the series gave it, which a move keeps. Creating ahead, moving,
  skipping, missing and undo all go by both, never by the day alone. When the series' times change, one of today that
  came, or was done, skipped or moved before now, stays; if its time is gone, it stands for the first new time of its
  day, so nothing is asked for twice.
- **Month ends:** a monthly or yearly date that a month doesn't have falls on that month's last day (the 31st is 30/04,
  29/02 is 28/02 in other years). RFC 5545 skips such months; Jess never does.
- **Summer time:** a local time that doesn't exist that day moves forward by the gap (02:30 becomes 03:30); a local time
  that happens twice is the first one. Two times of one day that come at the same moment stay two occurrences, so a day
  the clocks change has as many as any other.
- **`occurrences`:** one row per occurrence created, with its due time, its window, its status (open, done, missed,
  skipped) and its exception (moved, changed). An occurrence is not an item: the item shows its oldest open occurrence,
  and ticking the item finishes that one. Skip or move just this one changes only its row.
- **Missed occurrences of your tasks (D56):** each series on a schedule says what a missed one does. **Still needed**
  (the default): it stays open after its time, until done; the next is created on its own date all the same. **Skip if
  missed:** when the next one comes, the same day or later, an earlier one still open becomes missed. Routines that Jess
  runs follow §3.4 instead.
- Occurrences are created a few weeks ahead, as needed, not forever.
- **Flexible windows:** an occurrence can have earliest, ideal and latest times. If it needs your time, the solver
  places it; if it's Jess-only work, it runs at the ideal time when budget allows.

### 3.3 Conditions
- Small checks registered in code: a reply arrived on a thread, an event ended, an item changed status, a page changed,
  a parcel status. Each has a polling interval and an optional deadline ("when Bob replies, or Friday, whichever comes
  first").
- **On the web or in a connected app** ("when the ski pass goes on sale"), the check is a script of the library (§4.6)
  that Jess writes for it, within the rules for pages (§5.4) or the connection's reads (§5.2). One that can't be told by
  code reads what changed with a model, and only when it changed. Jess reads the page and gives the script its text: an
  error, a sign-in or a page the script doesn't recognise never fires it. The script takes that text and nothing else,
  so it is used at once though it was written from the page (D199).
- **Each condition keeps a small saved state** (a few KB: the last value it saw, a hash, a status), so "the page
  changed" or "the parcel status changed" is decided by comparing in code. A condition returns `{fire, state}`
  (OpenClaw's trigger scripts).
- The AI is called only when a check comes back true [user-c §10.7].
- A **follow-up** is an item whose wake is a condition with a deadline; a reminder on a condition is one too. It fires
  once, on whichever comes first.

### 3.4 Late wakes
If the server was down when something should have fired (during an update, a crash, a reboot):
- Each kind of wake has a **late limit**: how long after its time it's still useful. Defaults: morning brief until noon,
  a weekly-review prep until the review starts, condition checks always.
- **Reminders have no late limit (D57):** a late one always arrives, saying the time it was for and that Jess was
  offline. It never goes in a missed card.
- Within the limit it runs once, late.
- **Past the limit, nothing is skipped silently.** It becomes an inbox card: "Missed while I was offline: morning brief
  at 07:00. Run now / skip". Several missed wakes are grouped into one card. Unanswered, it expires to skip. You never
  have to remember that something was missed.
- It never runs several catch-ups of the same thing.
- Late limits are adjustable per routine, but the defaults should mean you never need to.
- Routines paused by time off (§3.11), by you (pause until, a paused space) or skipped once are skipped by design and
  don't produce missed cards.

### 3.5 Planning horizon and weekly objectives
- **Week by week by default** (the horizon is a user setting). Detailed blocks only for the current week; the next week
  is placed at the weekly review. Planning tasks finely further ahead rarely holds.
- Items further out get only a **feasibility check**: if a deadline is at risk given capacity (including upcoming trips
  and time off), it's flagged now.
- **Weekly objectives** are items chosen for a week, whatever their preset: a row of `week_objectives` (`item_id`,
  `week`, the week's first day; one per item and week). The item keeps its `due`, and its `time_box`, which is for a
  goal's own period such as a quarter. A task with no children is planned by its own estimate; choosing an item with
  children chooses its open tasks. An item with children may have an `estimate_min` larger than its tasks' together: the
  rest is planned as blocks of the item itself. It counts towards a longer goal through its parent or a `serves` link,
  as any item does. An open item last chosen for an earlier week is a suggestion for this one, worked out when the list
  is read, never stored; keeping it adds this week's row, dismissing it is remembered on the old one. Rows of past weeks
  stay, so the weekly review can score the last week and say how many weeks something has been chosen [features §7,
  §10].

### 3.6 Solver
- **Engine: OR-Tools CP-SAT**, part of Jess's core.
- **Plans against the combined busy view of all calendars** (§2.3).
- **Objective, in strict order of importance** (each level only breaks ties in the one above):
  1. Hard rules: never broken.
  2. **Priority and urgency:** urgent and due work is placed first and early. Urgency comes from slack (due − now −
     remaining effort − lead time for what depends on it) [features §7]. Within it: first what would otherwise miss its
     due date, then the week's objectives (§3.5), those carried over from an earlier week ahead of new ones, then the
     rest.
  3. Firm rules (broken only with your OK), soft rule penalties.
  4. **Stability:** as few moves as possible to blocks already planned. Only a tie-breaker; it never keeps an urgent
     task waiting.
- **Rule strengths:** meetings and fixed events are always hard. Your windows and scheduling rules carry the strength
  you chose (soft by default, as set at onboarding [features §4b]). Time-off rules (§3.11) are hard outside what you
  allowed, and need your approval for exceptions.
- Times in minutes, blocks snapped to 5 minutes. A time limit (~5 s) always returns the best plan found so far.
- **Firm rules and exceptions:** the solver can break one only if you've allowed it; otherwise it returns "fits only if
  I break X" as a decision card.
- **Windows:** named weekly ranges with exceptions, inherited space → project → mode → item. Reachability windows attach
  to places or modes (e.g. bank opening hours), to an item itself while its place has none (D90), and to people (§2.2):
  they count for an item that needs to reach its people, all of them together, and a person without any limits nothing
  (D140). An item left with no time at all isn't placed, and its reason names whose hours don't meet. Code intersects
  allowed and reachability windows before solving; the result is the "when it can happen" line on each item. The windows
  and days a level allows are a rule like the others, on that level (D88); where no level says anything, any of your
  windows is allowed. Each window also says whether it is for work, as the user sets it (Work and Deep work are, to
  start with; a new one isn't): only what follows the end of work reads it (§3.13, and what slipped [features §12]),
  never the solver or "when it can happen".
- **Rule vocabulary:** common rules are built-in types with parameters (work hours, buffers, gaps, blackouts, daily and
  evening caps, preferred windows, per-project weekly caps, maximum task length, allowed modes). **Custom rules**
  described in plain words become small Python functions that Jess writes and tests in the script library (§4.6); they
  **run in the sandbox**, never inside the solver, and return data (allowed, refused or penalised time ranges) that the
  solver consumes. Each runs at the version you said yes to (D189). One that crashes is repaired like any script (§4.6,
  D171); until then the current plan stays, whatever the rule's strength.
- **Between replans**, a new task is placed in free time only when it is due by the end of the planned week or was said
  to be for it (D111). The others are left to the next replan.
- **Capacity:** plans to your realistic capacity plus a buffer (§3.9), not to all free calendar time. It starts at the
  daily limit rule, which stays its ceiling.
- **The daily limit and breaks are rules of the vocabulary**, with their values and strength in your settings: 6 h a day
  (tasks, breaks and meetings), a break of 10 minutes after 2 h at most, 5 minutes of break per hour of work [features
  §7]. No such number is written in the solver.
- **Overtime (D205):** the daily limit, when it is "when possible", and the learned capacity (§3.9) are exceeded only
  for a task that is urgent or would otherwise miss its due date. The plan gives each such day with the task that caused
  it.
- **Pinned blocks:** a block you moved, in Jess or in Google, is fixed for the solver until you unpin it. One that
  collides with an appointment is never moved by itself: it is reported.
- **Output:** blocks with a reason each; items it couldn't place with the reason; rules it relaxed. Google writes are
  atomic, read back and compared, with undo [user-c §10.3]: each is noted first, a failure takes back those already made
  and names what it couldn't, and one cut short is checked against Google, never made again (D79).
- **Tests:** properties checked on every run (no collisions, never in the past, hard rules respected); regression
  scenarios taken from real Hermes weeks; summer-time, trip and time-off cases (§1.17).

### 3.7 Travel time
- **Travel times from Google's Routes API** (bike, transit, driving, walking). The same origin, destination, mode and
  time of day is asked once every few minutes: answers are kept in memory only, never stored, because Google's terms let
  no travel time be kept (D89). Positions are asked by the place's ID, or by the address when there is none, and kept in
  memory as briefly (D103). Bike and walking routes are in beta there, and bike isn't available in route matrices, so
  each bike trip is one route call (fine at personal volumes).
- **Mode per trip**, chosen by rules you set, with defaults such as: in your city → bike; other cities or beyond a
  distance → public transport; taxi when you say so or when nothing else works in time. Taxi = driving time plus a
  pickup buffer; bike adds a short parking buffer. Your city is what lies within a distance of home, which you set.
- **Never a guess.** Without a key, a position for both ends or an answer, the travel time is unknown, with the reason.
- The travel block shows the mode; change it per trip and Jess recomputes.
- Start and end points come from the previous and next events with a place, on any calendar; otherwise from where you
  are by default in that window (home, office, or the trip's base, §3.10).
- Travel blocks go to your main calendar as busy and move or disappear with the event [features §7]. With several
  accounts, that is the main calendar of the account that holds the event; for a task, of its space's account. Only busy
  events you accepted, with a physical place, get travel; it is written without asking.
- With less than three hours between two places, one trip goes straight from one to the other; with more, by where you
  are by default when there is time for it. A trip that can't be made in time is flagged. A travel block you moved or
  deleted stays as you left it (D92).

### 3.8 Estimates and capture
- **At capture, Jess interprets each item:** what it is, mode, estimate, place, windows, with a confidence level.
- **Clear items** are added at once (D105) and listed in the review with Jess's reading ("Call Marc → 15 min call,
  business hours"); you correct with one tap.
- **What you typed as a shortcut wins:** a project, label or priority set with `#`, `@` or `p1` is stored as said by
  you, and interpretation never overwrites it (D109).
- **Ambiguous items are not guessed.** If Jess can't tell what something is ("Marc", "call"), it asks. The item stays a
  candidate without an estimate until answered. A "call" may be a 2-hour meeting or a WhatsApp message; Jess must not
  assume.
- **Estimates start from history:** per mode and project, and from similar past items.
- **Learning without your help**, from signals: blocks done as planned, moved, split or extended; time between start and
  done; you changing a block's length in Google; how often a kind of task slips.
- **Optional quick feedback** in the evening wrap: "took longer / about right / quicker" for a few items, never all.
- Corrections are computed by scripts (a ratio per mode and project); more uncertainty means a bigger buffer.
- **From the first signal (D202):** each ratio starts at 1 and moves towards what was seen, by how much was seen. A
  project with little of its own takes its mode's ratio, and a mode with little takes that of everything. No minimum
  number of weeks or tasks.
- **The corrected length is what is planned (D201),** whoever gave the estimate. `estimate_min` keeps what was said and
  its origin, and the correction is never written over it, so ratios are always worked out against what was said. A
  block whose length you set yourself keeps it.

### 3.9 Capacity statistics
- A nightly script compares planned with done per weekday, mode and window over the last few weeks, and separates slips
  caused by outside events (a meeting added) from overcommitment [features §9c]. Trip and time-off days, and days of
  overtime (§3.6), are excluded from the baseline.
- The solver plans to the typical amount you actually complete, less a buffer, and never above the daily limit rule
  (§3.6). It starts from that limit and moves towards what is seen, as estimates do (§3.8).
- Done work is counted by its corrected length (§3.8), so a wrong estimate isn't taken for a lower capacity too.
- Drift (chronic slipping, estimates far off, a goal behind) is given by a query to the coaching part of a routine
  (§3.13, D203), never as a card or a notification.

### 3.10 Time zones and trips
- **Every window, routine and reminder has a time-zone mode:**
  - **Follows me** (default for work hours, personal windows, morning brief, evening wrap, personal routines and
    reminders): "7:00" means 7:00 wherever you are.
  - **Fixed zone** (meetings with others, reachability windows such as a bank's hours or a contact's working day,
    deadlines set by others): stays in its own zone.
- **Your current zone** comes from, in order: an active trip; otherwise your home zone. The app reports the device's
  time zone; a change that doesn't match a trip prompts a card, and home's zone stays until it is answered.
- **Trips** (`trips` table: place, zone, start, end, base address):
  - **Detected** from calendar events with places (flights, hotel stays) or a device zone change, and **confirmed with
    one card** ("You're in Lisbon Mon–Fri: plan in Lisbon time?"). Never applied silently.
  - **At least one night away** makes a trip, whatever the zone.
  - Travel days get reduced capacity: 2 h by default, a rule like the daily limit.
  - **Items tied to home** are held until you're back and listed on the trip's card: those with a place in your city by
    code, those without a place by one typed call, which you can untick.
  - **Travel modes switch** to the trip's defaults (bike off unless you say so; transit and walking instead).
  - The trip's base address is the default start and end point for travel blocks.
- Trips are projects with a place, one that exists already when it is the same trip, so packing lists, bookings and prep
  tasks live under them like any other project.

### 3.11 Time off (out of office)
Time off belongs to a space, and its event in the calendar says when (D206). What's acceptable differs for every person
and every trip, so there are no fixed modes: a period can carry **its own rules, described in your words.**
- **Where it comes from:** an event of the kind out of office on the main calendar of an account of the space. Two
  spaces off at once are two events. One that covers less than all of that day's work windows is busy time, nothing
  more.
- **Where Google has no such event** (its documentation has them for work and school accounts, on the main calendar, at
  times and never all day), time off is an ordinary event, tied to its `time_off` row. Jess writes one when asked. For
  one of yours, code picks the candidates (your own, of a whole day or more, not a birthday) and one narrow typed call
  says whether it looks like time off. The answer only raises a card, once for each event.
- **The event decides the dates.** Moved or made longer, the period follows; deleted, it ends. Jess's own changes to it
  are an event of yours without guests (D119). It always writes `declineNone`: Google never declines anyone for Jess.
- **Public holidays (D209):** the whole-day events of a public holidays calendar, which Google shares as a read-only
  calendar of its own, make a day off for work, with no `time_off` row. Which calendars count, and the holidays left
  out, are kept by calendar and by the holiday's name, so next year's follow. A working day said in a chat leaves out
  that date alone. Only the planner reads them: work isn't planned, and personal items may use the work windows.
  Routines, notifications and decisions don't change, and no briefing follows.
- **From description to rules** (principle "code enforces, prose advises" [features §2]): a structured-output call turns
  the description into typed rules, which are all code ever acts on:
  - **blocked time** (e.g. 08:00–18:00 every day): hard;
  - **allowed windows** with limits: maximum task length, allowed modes (e.g. quick, email), a daily cap in minutes;
  - **exception kinds**: what may *ask* to break the blocked time (e.g. urgent client calls); each exception always
    needs your approval;
  - **routines:** which pause, which keep running;
  - **notifications:** what may reach you (default: failures and reminders you explicitly asked for).
- **Confirmation card:** Jess shows the rules back in plain words with a preview of a typical day ("Daytime: nothing.
  Evenings 19:00–21:00: up to 3 small tasks, 30 min max. Urgent client calls: I'll ask you first."). You correct by
  talking; the rules apply once you confirm.
- **Without rules, or until they are confirmed:** fully off in that space.
- **Last time's rules:** the card offers those of the most recent period of the space with a similar title, else of the
  most recent one. They are copied, then yours to change.
- **During time off:**
  - **The other spaces** are planned as usual, and their items may also use the windows that the space that is off has
    for work. The daily limit holds.
  - The solver places only what your allowed windows permit; anything else of that space that can't fit before or after
    produces an approval card ("This only fits during your time off: Wed 15:00. Allow?"), and only for the exception
    kinds you listed. Nothing lands outside what you allowed without your yes.
  - **Routines:** those that bring you something (a brief, a wrap, a review, a part you answer) pause when they are
    about that space alone, or when every space is off. Otherwise they leave that space out. Those that work quietly,
    such as sorting mail, go on. What is paused is skipped, not caught up.
  - **Jess's own work goes on** (§3.13). What it ends with waits.
  - Decisions about that space are held until you return, except those your rules let through.
  - Meeting invitations are never accepted for you; they're flagged in the return briefing.
  - The first day back starts with a **return briefing**, in place of the brief: what happened, what was held, what
    needs you, invitations.
- **The automatic reply (D207)** is Gmail's own (`users.settings.updateVacation`), with the permission
  `gmail.settings.basic`. It reaches whoever writes, so it is an effect: a card with its text, its dates and who gets
  it, and a grant for exactly that (§1.5). `secrets` lets through reading and changing the automatic reply alone:
  Google's permission covers filters and other mail settings too, which it refuses. Time off that ends early or moves
  raises a card to change it.
- **Combined with trips:** a holiday abroad is a trip plus time off; both apply.
- Time-off events are read from the calendar and fail closed: if the calendar can't be read, Jess doesn't plan [user-c
  §3.5].
- Table: `time_off` (space, start, end, its event, description, typed rules, whether they are confirmed).

### 3.12 Notifications
- **Only five kinds can push** [features §22]: a decision whose deadline would pass before your next check-in; a failure
  of something you depend on; something you asked to be told about, at a time or on a condition (§3.3); your check-in
  times; a task you do together with Jess starting. Everything else goes to the inbox only. The kinds are an enum in
  code; no model can create a new kind.
- **Gate in code**, applied to every candidate notification:
  1. **Time off** (§3.11): for what is about a space that is off, only what the period's rules let through. What is
     about no space is held only when every space is off.
  2. **Quiet hours** (outside your personal and work windows, in your current zone, §3.10): held until they end, except
     explicit reminders and check-ins (D162).
  3. **Daily limit**, none unless you set one (D157): explicit reminders and check-ins don't count. Over it, items go to
     the inbox and the next check-in, and the last push of the day says how many wait and the earliest decide-by.
  4. **Decision deadlines:** pushed only if the next check-in comes after the decide-by; Jess picks a time outside quiet
     hours before the deadline.
  5. **Grouping:** notifications due within a few minutes of each other become one.
  6. **Already raised:** a matter whose card is open or dismissed isn't raised again unless its material state changed
     (`decisions`, §2.4, D161); failures follow the one-alert-per-incident rule (§3.1).
- **Delivery:**
  - **Web Push (VAPID)** to every registered device, its text encrypted for that device (D155). The VAPID key is a
    credential: `secrets` holds it and sends. An address to push to is accepted only when its host is a known browser
    push service's, so none can point into the network; iOS only once the app is added to the home screen. A
    notification's title says what it is about. On a device whose details are hidden, it is the assistant's name, from
    `assistant_name` (§1.19), and what is sent holds nothing else of the user's.
  - If the app is open and focused on a device, that device shows the notice in the app instead, and other devices
    aren't pushed.
  - **Slack DM** as an optional extra channel per kind.
  - Jess being down is covered by the outside heartbeat (§1.15), not by Jess.
- Each notification opens its card directly. "Less of this" is a row for that kind of card, or that routine or
  connection for a failure: from then on, what it covers goes to the check-in instead (D154). It is a command, with
  undo.
- Every notification, held or sent, is recorded in `notifications` with its reason, so Activity can answer "why did you
  ping me?".

### 3.13 Routines
- **A routine of yours** (§3.1) is an ordered list of parts (D156, D165). A part is of a kind built in code, with typed
  settings; your own: a name, what you want in your words, and optionally a brain page to keep it on; or a script or a
  skill of the library, with its settings (§4.6).
- **Built-in parts are queries.** Each returns typed rows and their links, or nothing, and then isn't shown. One call of
  a model per brief or wrap words them (typed output, §4.2), from those rows only. Rows that came from outside words,
  such as an email's subject, go in as outside text (§1.3), and make no tool call possible. If the call fails or the
  spending limit is reached, the rows are shown as they are.
- **Your own part** is an agent run with your words as its instructions, the tools of a chat and its limits (§1.3): in
  the review it is a chat you answer, elsewhere it ends in a few lines. Its effects follow the trust ladder. It can't
  change its own words, schedule or tools.
- **Parts with a run go one after the other,** each given what started the routine and what the parts before it found,
  typed when a script gave it. A script calls no model.
- **Started by an event,** a routine keeps from when it looks, and each event it found once, by a key of the event's
  own, so an outage loses none and repeats none. Several that wait make one run. Its first words may be someone else's:
  that run is tainted from its start (§1.3).
- **Asked for in a chat,** its first run ends in a card with what each part gave, and only your yes to that card turns
  it on.
- **A page from your template:** a copy of a brain page you named, a new one per time. Jess writes only inside the parts
  marked for it; code refuses a write that changes anything else.
- **Default times** come from the windows, and work ends with those that are for work (§3.6): a routine keeps
  `follows hours` or a time and days of its own. A change of windows moves the next wake.
- **What a routine showed is kept** with its run, so an earlier brief can be read again. What was answered in it is on
  the cards and items themselves.
- **The goals review** (D208) is a routine like the weekly one, on the first work day of the last week of the quarter
  unless you set its time, with its event in the calendar. It takes goals whose time box is a year, and objectives whose
  time box is the quarter. Every other goal comes in the weekly review by its `review_rhythm`, weekly when none is set.
- **The weekly review** keeps where you stopped and what you settled. Its objectives are proposals until you keep them
  (`week_objectives`, §3.5). One that is open or skipped for a week is one row, and its card follows it (D125).
- **Slow burn** (D158) is a query: open items of yours in a space that has it on, with no block, objective, step done or
  edit of yours for 4 weeks, not waiting, blocked or left alone. How often each was passed over is kept with it. Once a
  week the best of it is looked at for work Jess could do (D195, D196). What its work adds under it, the steps left for
  you included, doesn't count as something that happened to it.
- **Put off** (D159) counts, for an item, the times a block of its passed without it being done and was moved, by Jess
  or by you, since it was last worked on. An event that took its place doesn't count.
