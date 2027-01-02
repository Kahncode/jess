# Jess — Decisions

Why Jess is built the way it is. Each entry: the decision, the reason, what was rejected, and when. The specs say *what*
and *how*; this log says *why*, so a choice isn't reversed without seeing what it was protecting.

Rules for this log:
- The entries are in the files below, by number. A new one goes at the end of the last file, under a heading with its
  topic and date. A new file starts every 50, and gets its row below and in the [spec README](README.md).
- Add an entry when a decision closes off a real alternative. Keep it to a few lines.
- Never edit an old entry to change its meaning. Supersede it with a new entry and mark the old one **Superseded by
  Dn**.
- Build-order decisions live in [00-implementation-plan.md](../plan/00-implementation-plan.md) ("Decisions settled in
  this plan"), not here.

Sources: the design discussion of 06–13/12/26, the spec discussions of 13–14/12/26, and the code-review brainstorm of
15/12/26 (nod, Hermes and OpenClaw source review, [code-critique.md](../research/code-critique.md)).

## The entries

| File | Numbers | Topics |
| --- | --- | --- |
| [d001-d050.md](decisions/d001-d050.md) | D1 to D50 | Origin and scope, architecture, approvals and trust, knowledge and learning, engineering defaults, connectors, updates, brand |
| [d051-d100.md](decisions/d051-d100.md) | D51 to D100 | Brand, building, data, access, time, release tags, themes, vault and backups, Google, the calendars, Activity, planning the week, chat and models |
| [d101-d150.md](decisions/d101-d150.md) | D101 to D150 | Chat and models, places, breaking things before 1.0, adding things, approvals, trust and the sandbox, user B's interview, brain, email |
| [d151-d200.md](decisions/d151-d200.md) | D151 to D200 | Email, notifications and routines, reading aloud, import, the web, connections and other agents, runs, files, scripts, planning rules, the home route, Drive, Jess's own work, watching the web |
| [d201-d250.md](decisions/d201-d250.md) | D201 to D250 | Capacity, coaching and goals, time off, the Inbox's groups, Markdown, models from several places, browser and purchases |

## Open, not yet decided
- **Payments made for agents:** which one a person in Spain can use (D216). Research notes in
  [payments-notes.md](backlog/payments-notes.md).
- **Budget:** compute budget as currently specced; further ideas parked in [budget-notes.md](backlog/budget-notes.md).

## Visual direction (06–13/12/26)

Input to the design gate (plan, gate D). Superseded in part: the accent's value and the nod mark by D37, the paper by
D43, what amber means by D44, the motion by D45.
- Jess is a **sibling of fact**: reuse fact's base tokens (paper `#f0ece1`, ink, line, radius, shadows) and swap fact's
  sage primary (`#5a7560`, dark `#86a28b`) for a **terracotta** accent (~`#B5704F`). Amber stays the shared "needs you"
  signal; brick means failed.
- Style: mostly empty screens ("nothing needs you"), one-tap approvals with a code-built summary, a humanist sans, a
  lowercase "jess" wordmark with a nod mark, slow and subtle motion, a terse voice ("Booked. Want the receipt?").
