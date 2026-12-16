# Jess — Features: Items, spaces and labels (§3, §4)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps sections to files and explains the other citations.

## 3. Core model: one primitive

Everything is an **item**. Items connect by **contains** (parent/child), **blocks** (dependency) and **serves** (contributes to). Items have optional **facets**:

| Facet | Meaning |
|---|---|
| status | not started, planned, in progress, waiting, done (+ paused, dropped for projects) |
| priority | urgent, high, medium, low — its own field; nothing outranks it implicitly |
| owner | me, Jess, together, waiting on someone (with who/what/nudge date) |
| done state | finite or ongoing |
| due date | a real deadline (external, never invented) |
| estimate | expected effort in minutes; sets block length |
| slot | when it's planned: a timed block or a date-only "sometime that day" |
| recurrence / wake condition | repeats, or wakes when something happens |
| place | where it happens, if somewhere physical; drives travel time |
| mode | what kind of slot it needs: deep, quick, call, email, errand, admin, social… |
| flags | splittable, fixed (never moved by the solver), time window (e.g. mornings only) |
| measure | KPI with target and current value, and how it's measured |
| time box | e.g. Q1 2027 |
| review rhythm | weekly, quarterly… |
| labels | life areas (home, couple, business…) |
| origin | where it came from; immutable |

Body holds substance (research, drafts, links); comments hold the shared log between you and Jess [user-c §2].

**Named types are presets:**
- **Task**: leaf, done state, effort, maybe a slot.
- **Project**: has children; finite (a trip) or ongoing (Jess itself). Ideas are projects not started. Occasions (birthday, wedding) are projects. Each client is a project.
- **Goal**: a measure (sometimes qualitative), serves-links, review rhythm. A lens across projects, not a level in the hierarchy.
- **Objective (OKR)**: a goal with a time box. Key results are child items with measures. Initiatives are projects that serve it.
- **Routine**: an item with recurrence.
- **Follow-up**: an item with a wake condition.

Jess's behaviour follows facets, not type names: measure → tracked (script where possible, derived from tasks, or asked in review); review rhythm → appears in that review; when → scheduler; children → progress rolls up. UX can still show each type its own way.

**Body vs update log.** The body is the current truth about the item and gets rewritten. The update log is append-only history: status changes, progress notes, comments from you and Jess.

**Proposals and validation.** New work comes from three sources: Jess's own breakdowns and plans, extraction from outside content (email, documents, meetings), and suggestions from patterns. Creating items follows the trust ladder per source and kind: e.g. Jess's breakdown of a project you gave is added directly with "added 8 tasks · undo"; items extracted from outside content start as **candidates** (no slot or priority) until confirmed [user-c §2]. Jess tracks accept / edit / reject rates per source and kind and proposes raising trust when you always accept. Items that originate from outside content stay marked as such and can never trigger an effect without approval, whatever their trust level.

**Progress.** Finite projects show progress against their known backlog (done vs total estimate), with an indicator when the backlog grows. Ongoing projects show throughput (done this week/month) instead of a percentage. Goals and objectives show their measures.

## 4. Spaces, labels and projects

- **A space separates accounts and rules**, nothing more. Realistically two: **Work** and **Personal**. A space has its own connected accounts (work Google vs personal Gmail, your Slack), its own windows and its own trust settings.
- **Spaces keep things tidy, they are not walls.** Jess sees everything across spaces: one briefing, one plan, one search, one brain. Personal items are planned with personal accounts and rules, work items with work ones; views filter by space.
- **Clients are projects** inside Work, not spaces. **Life areas** (home, couple, health, fashion) are **labels**.
- **Confidentiality is a general rule, not a setting** (§18): your private data is treated as confidential by default, and Jess never sends material to a recipient it isn't meant for. Nothing needs marking.
- **Shared by default:** skills, knowledge and rules apply everywhere unless limited to one space.
- Working agreement and method: global defaults, optionally overridden per space.
- Family members are separate users, not spaces (later).
