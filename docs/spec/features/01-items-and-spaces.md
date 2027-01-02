# Jess — Features: Items, spaces and labels (§3, §4)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 3. Core model: one primitive

Everything is an **item**. Items connect by **contains** (parent/child), **blocks** (dependency) and **serves**
(contributes to). Items have optional **facets**:

| Facet | Meaning |
|---|---|
| status | not started, planned, in progress, waiting, done (+ paused, dropped for projects) |
| priority | urgent, high, medium, low — its own field; nothing outranks it implicitly |
| owner | me, Jess, together: who does the work, also once a wait ends |
| done state | finite or ongoing |
| due date | a real deadline (external, never invented) |
| estimate | expected effort in minutes; sets block length |
| slot | when it's planned: a timed block or a date-only "sometime that day" |
| recurrence / wake condition | repeats on a schedule or some time after it was last done, or wakes when something happens |
| reminder | a time, or a condition, at which Jess reminds you of it |
| place | where it happens, if somewhere physical; drives travel time |
| people | who it is with, one or several, and whether it needs to reach them (D140) |
| mode | what kind of slot it needs: deep, quick, call, email, errand, admin, social… |
| flags | splittable, fixed (never moved by the solver), time window (e.g. mornings only) |
| measure | KPI with target and current value, and how it's measured |
| time box | e.g. Q1 2027 |
| review rhythm | weekly, quarterly… |
| labels | life areas (home, couple, business…) |
| origin | where it came from; immutable |

Body holds substance (research, drafts, links); comments hold the shared log between you and Jess [user-c §2].

**Named types are presets:**
- **Task**: done state, effort, maybe a slot. It can hold smaller tasks and stays a task: having steps inside never
  makes it a project (D123).
- **Project**: has children; finite (a trip) or ongoing (Jess itself). Ideas are projects not started. Occasions
  (birthday, wedding) are projects. Each client is a project.
- **Goal**: a measure, serves-links, review rhythm. A lens across projects, not a level in the hierarchy.
- **Objective (OKR)**: a goal with a time box. Key results are child items with measures. Initiatives are projects that
  serve it.
- **Routine**: an item with recurrence that Jess runs (the morning brief, sorting mail). A task of yours can repeat too
  (an oil change); it stays a task, in your lists.
- **Follow-up**: an item with a wake condition ("when the room is booked, or Friday").

Jess's behaviour follows facets, not type names: measure → tracked (script where possible, derived from tasks, or asked
in review); review rhythm → appears in that review; when → scheduler; children → progress rolls up. UX can still show
each type its own way.

**Waiting** is a status, never an owner. It comes with who you're waiting on, for what, and when to chase. The owner
stays who it was, so when the wait ends it's clear who continues.

**Repeating (D55, D56).** Something repeats in one of two ways:
- **On a schedule:** every 2 years from a date (the car's inspection), every Monday, the 1st of each month. It comes
  every so many days, weeks, months or years; on chosen days of the week, on days of the month (the last included) or on
  its first, second, third, fourth or last Monday, say; in chosen months of a year. It goes on until you stop it, until
  a date, or for a number of times. Doing one late doesn't move the next.
- **After you last did it:** 12 months after the last oil change. The next date counts from the day you did it, so there
  is only ever one open.

Either way it can have a time of day; without one, it is some time that day. On a schedule it can have **several**
(D190): 08:00 and 20:00, or every 3 hours from 09:00 to 18:00, which is 09:00, 12:00, 15:00 and 18:00. Each is an
occurrence of its own, and "10 times" counts each of them. Before you save how it repeats, Jess says the next times
back.

Each time it comes is an **occurrence**, which can be moved, skipped or changed alone. Ticking it finishes that
occurrence; the item stays, with the next one. For a schedule, you choose once what a missed one does: **still needed**
(the default) keeps it open, marked late, until you do it, while the next comes on its own date; **skip if missed**
records it as missed when the next one comes, so a chore like watering never piles up. Several times a day, the next one
may be later the same day: the 08:00 one is missed once 20:00 comes, and still needed leaves each to do, as the form
says. Jess doesn't ask about each missed one. Times follow you when you travel (§7b), unless you fix their time zone.
Changing the times keeps what already came today: moving 09:00 to 18:00 at noon doesn't ask for it again at 18:00.

**Reminders.** Any item can carry a reminder: at a time ("at 14:30", "a week before it's due"), or when something
happens ("when the room is booked, or Friday at the latest"). It arrives as a card in your Inbox, with Done (which
finishes the item, or this occurrence of a repeating one), In an hour and Tomorrow. A reminder always arrives, however
late: if Jess was offline at that time, it says so (§8). Finishing or dropping the item, wherever you do it, takes its
card out of the Inbox, and no reminder comes for it after that; undoing it, or opening the item again, puts back a card
that was still waiting.

**Blocked by (D220).** An item can wait for others, as many as needed: "Send the invitations" waits for "Book the venue"
and "Agree the guest list". These are links between items, never words in a note, so planning, the next step and the
timeline all follow them. Near the end of its page, below the notes and files, an item lists what blocks it and what it
blocks, each a link to that item with its status, and you add or remove them there, or by telling Jess in a chat, with
Undo. Jess can also propose some when it breaks work down. Something blocked is never planned before what blocks it, and
says what it waits for. Two items can't block each other, directly or through others: Jess refuses and says which ones
would. A blocker done or dropped no longer blocks. What is in a blocked item waits with it, and nothing waits for what
it is itself in, so a move that would make two items wait for each other is refused too.

**Dropping.** Drop is the only way to get rid of an item; there is no delete. A dropped item leaves your lists with
everything under it, and can be brought back.

**Finishing a project.** Marking a project done while tasks are open asks first: "3 tasks are still open", with "Drop
them" or "Keep the project open", so nothing is planned for a finished project. Finishing its last task never finishes
the project by itself: more may still come.

**Body vs update log.** The body is the current truth about the item and gets rewritten. The update log is append-only
history: status changes, progress notes, comments from you and Jess. If the body changed while you were editing it, your
save is held and you see both versions.

**Writing in Markdown.** Notes, pages of the Brain and skills are written in one field, with Write and Preview; the
preview looks as the text will once saved. They follow GitHub's Markdown, and a line break is a new line. A checkbox in
them is only shown: a step to tick is a subtask (D211).

**Proposals and validation.** New work comes from three sources: Jess's own breakdowns and plans, extraction from
outside content (email, documents, meetings), and suggestions from patterns. Creating items follows the trust ladder per
source and kind: e.g. Jess's breakdown of a project you gave is added directly with "added 8 tasks · undo"; items
extracted from outside content start as **candidates** (no slot or priority) until confirmed; a line you type is one
until it is sorted, with the priority you typed (§5), and so is what another agent of yours adds until you keep it, with
the priority it gave (§18b) [user-c §2]. Jess tracks accept / edit / reject rates per source and kind and proposes
raising trust when you always accept. Items that originate from outside content stay marked as such: an action they lead
to that reaches someone shows a card, unless you allowed everyone it reaches by name (§18).

**Progress.** Finite projects show progress against their known backlog (done vs total estimate), with an indicator when
the backlog grows. Ongoing projects show throughput (done this week/month) instead of a percentage. Goals and objectives
show their measures.

**Every goal has a number (D204).** You say the goal in your words, and Jess proposes on a card how to measure it:
counted from your tasks, read by a script from a connected app or a page, or asked at the review. With nothing better,
it is the work done of all that serves it or is under it, by the time each task takes.

**At risk.** Code compares where a goal is with a straight line from its start to its target date. The next steps of one
that is behind are suggested first for the week (§10). They never go ahead of due dates.

**Next step.** Anything with open tasks inside (a project, an objective, a task) shows its next step beside its
progress: the first of them that isn't blocked or waiting, the earliest planned first, then by priority (D123). Code
picks it, never a model. When all that is left is waiting, it says on whom. When nothing is left to do but it isn't
done, it has no next step: it says so, and the weekly review asks what comes next (§10).

## 4. Spaces, labels and projects

- **A space separates accounts and rules**, nothing more. Realistically two: **Work** and **Personal**. A space has its
  own connected accounts (work Google vs personal Gmail, your Slack), its own windows and its own trust settings.
- **Spaces keep things tidy, they are not walls.** Jess sees everything across spaces: one briefing, one plan, one
  search, one brain. Personal items are planned with personal accounts and rules, work items with work ones; views
  filter by space.
- **A task is always in its project's space.** Moving a project to another space moves everything in it. Links such as
  "blocks" work across spaces. A space can be removed only once it's empty, and never the last one; Remove offers to
  move everything in it to another space, finished and dropped items included, and one undo brings back the space and
  what it held.
- **Clients are projects** inside Work, not spaces. **Life areas** (home, couple, health, fashion) are **labels**.
- **Labels come from you, or from Jess with your yes.** There is no list to fill in first:
  - **You** add a label on any item, by picking one or typing a new name. The life areas picked in onboarding are the
    first ones.
  - **You can ask Jess** to create, rename, merge or remove labels, and to label items. It does what you asked at once,
    with undo.
  - **Jess labels the items it adds** with labels you already have.
  - **Jess suggests a new label** when at least three open items share a life area that none of your labels covers: one
    Inbox card, with the items that would get it, and never a notification. A label you decline isn't suggested again.
  - Settings lists them, to rename or remove. Removing a label leaves its items as they are.
- **Confidentiality is a general rule, not a setting** (§18): your private data is treated as confidential by default,
  and Jess never sends material to a recipient it isn't meant for. Nothing needs marking.
- **Shared by default:** skills, knowledge and rules apply everywhere unless limited to one space.
- Working agreement and method: global defaults, optionally overridden per space.
- Family members are separate users, not spaces (later).
