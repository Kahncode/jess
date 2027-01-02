# Jess — Features: Method, scheduling, trips and the time engine (§6, §7, §7b, §8)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 6. Method: built in, adjustable

- Jess runs the productivity method for you; you never "do GTD".
- **Built-in mechanics (code, same for everyone):** one trusted list, next steps, regular review, attention budget for
  slow-burn work, limit on work in progress, every item gets do / delegate / defer / drop.
- **"How to work with me" is one page with two headings** (D112): how to work with me, and how to judge tasks, which is
  the method. It ships with a good default, has a size cap, and a space can add its own.
- **The method (prose, user-editable):** how to classify and weigh items (Eisenhower, GTD, your own mix). Ships with a
  good default. Jess reads it when it sorts and plans. Code never acts on its words: when you write something strict
  ("no calls before 10"), Jess offers a card to make it a schedule rule, which you can see and edit (D106).

## 7. Scheduling

- **Solver (generic code):** places blocks under constraints, by priority/due with overdue first; rebalance before drop
  (shorten splittable, move flexible, drop only with your yes); re-solves the whole remaining window in one pass; never
  in the past; collision-free by construction [user-c §3.3]. Priority always beats keeping the plan stable.
- **One combined view of your time:** every calendar from every account counts, so a personal appointment (and its
  travel) blocks work planning too.
- **Scheduling policy (yours):** fixed constraints (meetings, booking-link holds, time off), your windows (work hours,
  deep-work mornings, gaps, breaks) and placement rules (business-hours personal tasks, call blackouts). Common rules
  come as a built-in vocabulary; unusual ones become small tested Python constraints that Jess writes from your
  plain-language description. One source for each rule (Hermes had code, memory and prose disagreeing) [user-c §10.6].
- **Time windows (core concept from day one).** Named windows of your time, e.g. business hours, personal hours,
  deep-work mornings, "Client A days: Mon–Tue". Every item gets its allowed windows by inheritance: space default →
  project → mode → task override. Projects can also carry caps (e.g. Client A max 16 h/week). A project's windows, days
  and cap are set on its own page and listed with all your other rules in Settings. Separately, **reachability windows**
  describe the other side: a bank's opening hours, a call blackout, someone's time zone. Opening hours belong to the
  place when there is one, so they count for every task there, and else to the task (D90). A person's hours are on their
  page, and count for each task that needs to reach them; with several people, all of them must be free to answer
  (D140). No time in common: the task isn't planned, and Jess says whose hours don't meet. The solver only places an
  item where your allowed windows and their reachability overlap; you see this as one "when it can happen" line per
  item. Rules attach to classes of work too ("calls only in the morning"). A window is **for work or not, as you say**;
  Work and Deep work are, to start with. That decides when work ends, for what follows your hours (§10, §12), and which
  hours your other spaces may use on a day off work (§7b), and nothing else: not what may be planned in it.
- **Rule strength, so the solver never gets stuck.** Hard (never broken: meetings, the blocked part of time off), firm
  (broken only with your OK), soft (preferences, cost a penalty). Your windows and rules start soft and you choose their
  strength. The solver minimises penalties; when nothing fits, it relaxes soft rules first, then asks before breaking a
  firm one.
- **Urgency from slack, for everything.** Any item with a due date (task, decision, follow-up) gets more urgent as its
  slack shrinks: due date − now − remaining effort − lead time for what depends on it. One rule for all item types;
  nothing is left for the day before.
- **Week by week, from the week's objectives.** Detailed planning covers the current week. **Weekly objectives** are
  what you want done by the end of the week, usually a dozen or more: most are a single task, some a result with several
  tasks ("5 applications sent"), some a project. An objective is the item itself, chosen for that week, never a second
  item wrapped around it. You choose them at the weekly review, on the week view or on any task's page.
- **Chosen for a week isn't due that week.** The due date stays as it is, and may be later or missing. Objectives are
  planned before other work, unless that work would then miss its due date. One not done is never late.
- **Unfinished objectives carry over as suggestions.** They come first in the next week's list, already ticked, with how
  many weeks each has been chosen: you keep them all with one tap or untick some. This happens at the weekly review, or
  in the objectives tab if you skipped it. Once kept, they are planned before the week's new objectives. Nothing is
  copied without your yes.
- **The week view has two tabs:** the calendar, and the objectives as a list with when each is planned, its due date and
  what is done. The tabs follow the week shown, so next week's objectives can be filled in early.
- **Calendar:** Google is the time store. Task blocks live on a separate **Jess calendar** so they never block booking
  links. Jess's app has its own week view where task blocks are clickable and look different from meetings. Notion
  Calendar is no longer needed.
- **Travel time is its own block.** Anything with a place gets separate travel blocks before and after, computed from
  your previous and next location and your mode (bike in your city, transit, taxi). They are written to your main
  calendar as busy, so nobody can book you while you're on the way, and they move or disappear when the meeting moves.
  The meeting itself stays a normal calendar event.
- Appointments always beat planned work. Out of office comes from the calendar and fails closed. Calendar reads fail
  closed. Timezones and summer time handled correctly [user-c §3.4–3.5, §10.3].
- Daily conflict check proposes moves; nothing moves without your yes, except blocks displaced by new appointments and
  tasks that slipped (§12), which are reported in one line.
- Every plan change has an undo.
- **You plan together, once a week.** The weekly review (Fridays 16:00 by default, yours to move [§10]) is where the
  week is planned: Jess prepares it, you settle the objectives and what doesn't fit, then the next week is planned. In
  between, you replan when you like, what slipped moves into free time (§12), and only small things happen without you:
  a new task for this week in free time, a block displaced by an appointment.
- **What didn't fit is one list** on the week view, after every plan. Each task says why, and offers only the ways out
  that exist: next week, drop it, or allow one exception to a rule. Jess never drops or breaks a firm rule by itself. A
  task that would miss its due date is also an Inbox card.
- **Replan** is a button on the week view, beside asking in chat and the weekly review. The plan is written to the Jess
  calendar at once, with one undo for the whole plan; you then amend it by moving blocks, replanning or talking. Only
  the first plan, in onboarding, is shown before it is written.
- **You move blocks yourself**, in Jess or in Google. Moving never replans anything else: you move what you want, then
  ask for a replan. A block you moved is pinned, with a mark: a replan leaves it where you put it until you unpin it.
- **What gets planned:** every active, unfinished task owned by you or together that isn't waiting or blocked, a
  repeating one by its current occurrence. By priority and urgency until the week is full; the rest are in the list of
  what didn't fit.
- **A new task** due this week, or that you said is for this week, is placed by itself when it fits in free time without
  moving anything. Any other waits, unplanned, for the weekly review or your next replan (D111). When it is urgent and
  something has to move, Jess asks with a card.
- **How full a day gets and when you pause are your rules**, not Jess's: they ship as defaults, and you change them in
  Settings or by saying so. The defaults: 6 h a day of planned tasks, the breaks between them and meetings together; at
  most 2 h without a break of 10 minutes; 5 minutes of break for each hour of work, taken together after longer work (1
  h 50 of deep work, then 10 minutes).
- **Overtime, when it has to be (D205).** Your daily limit and your usual capacity give way by themselves for work that
  is urgent or would otherwise miss its due date, and for nothing else. The plan says so: "Thursday is 8 h: the quote is
  due Friday". A limit you made "ask first" or "always" holds as it says. A week of overtime doesn't raise what Jess
  thinks you usually get done.
- **A task without a length isn't placed**, and says so. Capture infers the length and learns from your corrections, and
  asks when it isn't sure [§5].

## 7b. Trips and time off

- **Trips.** A trip is at least one night away, also in the same time zone. When Jess sees you'll be elsewhere (a flight
  or hotel in your calendar, or your phone's time zone changes), it confirms with one card: "You're in Lisbon Mon–Fri:
  plan in Lisbon time?" Then:
  - Your own windows and routines **follow you** (7:00 brief at 7:00 local); meetings and other people's hours stay in
    their own time zone.
  - Travel days get lighter planning; what has a place in your city waits until you're back. For tasks without a place
    ("fix the kitchen drawer"), Jess says on the card which ones it thinks wait for home, and you untick any.
  - Travel modes switch to the trip's defaults (no bike abroad unless you say so).
  - A time zone that changes without a trip only asks. Until you answer, home time stays.
  - The trip is a project, one you already have for it or a new one, so bookings, packing and prep live under it.
- **Time off lives in your calendar (D206).** You are off in a space: an out-of-office event on a work account's main
  calendar means off work, one on your personal one means off personal, both mean fully off. It counts the same whether
  you made it in Google or asked Jess, and everything else follows from it: what is planned, which routines run, what
  can notify you. One shorter than a working day is only busy time.
  - **Public holidays (D209)** count as off work, from the public holidays calendars you have in Google. You say in
    Schedule rules which ones you respect: a whole calendar, or a holiday in it, for every year. For one day you can
    also just tell Jess that you work. They pause nothing and bring no return briefing: a holiday is a day like a
    Sunday.
  - **Where Google has no such event,** as on personal accounts, time off is an ordinary event. Jess writes one when you
    ask. When one of yours looks like time off ("Ski week"), Jess asks once: "Is this time off?"
  - **Off work only,** your personal tasks may also use your work hours on those days. That is often when they get done.
    The daily limit still holds.
  - **The event alone means fully off** in that space: nothing planned, and only failures and reminders you explicitly
    asked for can reach you about it.
  - **You can say what is fine,** in your words: "nothing during the day, small things in the evening are OK, client
    calls only if really urgent". What's acceptable differs for everyone and every trip, so there are no fixed modes.
    Jess shows back the rules it understood, with a preview of a typical day: what's blocked, when small tasks are
    allowed and how much, which things may ask for an exception, which routines pause, what can notify you. You correct
    by talking; until you confirm, you are fully off.
  - **The next time,** Jess offers the rules of your last time off that was like this one. There is no list of profiles
    to keep.
  - Anything outside what you allowed never lands in your time off without your yes ("This only fits during your time
    off: Wed 15:00. Allow?"), and only for the kinds of things you said could ask.
  - **Jess goes on working:** it sorts mail, researches and drafts. What it made waits for your return, and nothing is
    sent without your yes. Routines that bring you something pause; the brief goes on while a space isn't off, without
    what is off.
  - Decisions wait for your return unless your rules let them through; invitations are never accepted for you, and Jess
    never has Google decline them.
  - **An automatic reply in Gmail** (D207): Jess turns it on when you ask, or offers it when you say you are off. You
    see its text, its dates and who gets it on a card first.
  - You come back to a **return briefing**, in place of the first morning brief: what happened, what was held, what
    needs you, the invitations.
- A holiday abroad is a trip plus time off; both apply.

## 8. Time engine: wakes, not cron or heartbeats

- Everything (routines, follow-ups, slow-burn touches, reminders, tasks you do together) has a **next wake time**.
- Recurring items are **series with per-occurrence exceptions** (move or skip just this one), the calendar standard
  model. A series repeats on a schedule or some time after it was last done; a missed occurrence stays until done or is
  skipped, as you chose for that item [§3].
- **Flexible windows:** "Sunday evening to Monday morning, ideally Monday 9:00"; Jess places it inside the window.
- **Conditions:** "when Bob replies", "when the parcel ships"; cheap code checks, Jess wakes only when true. A check
  remembers the last value it saw, so "the page changed" or "the parcel status changed" needs no AI call; routines whose
  sources show no change since a successful last run are skipped.
- **A task you do together wakes Jess** at its slot; no polling jobs [user-c §10.7].
- Routine output uses typed results (deliver, silent, progress, failed, needs you), not magic strings. A routine exists
  only if registered and test-fired [user-c §4].
- **Failures stay quiet but visible:** a failing routine retries with growing gaps; you get one alert per problem, not
  one per attempt, with a reminder if it lasts; something that needs you stays flagged until it's resolved.
- **Nothing missed silently:** if Jess was offline when something should have run, it runs late while still useful,
  otherwise it asks you "run now / skip". **Reminders always arrive**, however late, saying they are late (D57).
- **Jess being down is noticed from outside:** an outside monitoring service alerts you directly if Jess stops checking
  in or backups stop.
