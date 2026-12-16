# Jess — Features (agreed so far)

Status: draft from the spec discussion of 13/12/26, revised during the technical phase (13–14/12/26: spaces simplified; trips, time off, notifications and import refined; shadow mode dropped), and on 15/12/26 after a source-code review of nod, Hermes and OpenClaw (`research/code-critique.md`; reasons recorded in `spec/decisions.md`: declines, always-on context, fact confidence, scripts first in one shared codebase, no insecure defaults). Checked for consistency with the technical spec in `spec/technical/` (cited as [tech §n]), which holds the technical decisions. Build order is in `plan/00-implementation-plan.md`. Evidence from a current Hermes setup is in `research/user-research/user-c-hermes-setup-analysis.md` (cited as [hermes §n]). Those citations show the problems found in practice; they are evidence, not designs Jess must copy.

## 1. What Jess is

A security-first, tasks-first personal assistant that asks little. Your control center for tasks, projects, goals, time, email and follow-ups. It emulates the relationship with a human personal assistant (delegation, check-ins, a shared to-do list) without pretending to be a person.

### What Jess is not
- Not a coding agent or app builder.
- Not general computer use. It never touches your computer; desktop agents do that.
- Not a chatbot companion: no personality or role-play by default (an optional soul file exists for those who want one).
- Not a generic agent framework or plugin platform.
- Not a replacement for your apps; it works through Google, Slack, etc.
- Never takes orders from what it reads (emails, web pages, documents, imports).
- Never holds your passwords or card numbers where the AI can see them.
- Never sends your private information to someone it isn't meant for.
- Doesn't ask permission for everything, but never does anything risky without it.

## 2. Principles

1. **Tasks first.** Everything becomes an item in Jess's own system. Chat is an interface, not the store. Commitments ("check back Thursday") are items, not chat history.
2. **Scripts first (hard rule, not user-configurable).** Every job uses the lowest rung that works: (1) script only, (2) script + one narrow AI decision with typed output, (3) agent run, only for exploration. A fully scriptable job never spawns an agent. **Anything that can be scripted is a script from the start**, never a prose skill first, and Jess's scripts live in one shared, well-architected codebase (§17). Repeated agent work is pushed down the ladder. The AI never places time slots; a solver does [hermes §3.3].
3. **Code enforces, prose advises.** Rules that must hold live in code. Prose (method document, working agreement, time-off descriptions) is turned into structured fields that code acts on. Hermes shows the failure mode: rules restated in capitals in every prompt, broken repeatedly, finally moved to code [hermes §10.1].
4. **Clean conversation.** Jess answers when you talk to it. Every piece of work ends as an answer, a question, or "stopped because…". Tool calls, transcripts and costs are hidden behind "show work" on each reply (nod reference).
5. **Asks little, learns how you delegate.** No hard settings matrix; a working agreement that evolves (§9).
6. **Security you can feel.** Risky actions show a card built by code from the real action. Outside content can never instruct Jess.
7. **Keep it simple.** It must stay maintainable by one person.
8. **No insecure defaults.** No security setting ever defaults to the less safe option; anything that weakens protection is something you turn on, knowingly. (In Hermes, the egress proxy, container sandbox, write staging and skill scan all ship switched off.)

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

Body holds substance (research, drafts, links); comments hold the shared log between you and Jess [hermes §2].

**Named types are presets:**
- **Task**: leaf, done state, effort, maybe a slot.
- **Project**: has children; finite (a trip) or ongoing (Jess itself). Ideas are projects not started. Occasions (birthday, wedding) are projects. Each client is a project.
- **Goal**: a measure (sometimes qualitative), serves-links, review rhythm. A lens across projects, not a level in the hierarchy.
- **Objective (OKR)**: a goal with a time box. Key results are child items with measures. Initiatives are projects that serve it.
- **Routine**: an item with recurrence.
- **Follow-up**: an item with a wake condition.

Jess's behaviour follows facets, not type names: measure → tracked (script where possible, derived from tasks, or asked in review); review rhythm → appears in that review; when → scheduler; children → progress rolls up. UX can still show each type its own way.

**Body vs update log.** The body is the current truth about the item and gets rewritten. The update log is append-only history: status changes, progress notes, comments from you and Jess.

**Proposals and validation.** New work comes from three sources: Jess's own breakdowns and plans, extraction from outside content (email, documents, meetings), and suggestions from patterns. Creating items follows the trust ladder per source and kind: e.g. Jess's breakdown of a project you gave is added directly with "added 8 tasks · undo"; items extracted from outside content start as **candidates** (no slot or priority) until confirmed [hermes §2]. Jess tracks accept / edit / reject rates per source and kind and proposes raising trust when you always accept. Items that originate from outside content stay marked as such and can never trigger an effect without approval, whatever their trust level.

**Progress.** Finite projects show progress against their known backlog (done vs total estimate), with an indicator when the backlog grows. Ongoing projects show throughput (done this week/month) instead of a percentage. Goals and objectives show their measures.

## 4. Spaces, labels and projects

- **A space separates accounts and rules**, nothing more. Realistically two: **Work** and **Personal**. A space has its own connected accounts (work Google vs personal Gmail, your Slack), its own windows and its own trust settings.
- **Spaces keep things tidy, they are not walls.** Jess sees everything across spaces: one briefing, one plan, one search, one brain. Personal items are planned with personal accounts and rules, work items with work ones; views filter by space.
- **Clients are projects** inside Work, not spaces. **Life areas** (home, couple, health, fashion) are **labels**.
- **Confidentiality is a general rule, not a setting** (§18): your private data is treated as confidential by default, and Jess never sends material to a recipient it isn't meant for. Nothing needs marking.
- **Shared by default:** skills, knowledge and rules apply everywhere unless limited to one space.
- Working agreement and method: global defaults, optionally overridden per space.
- Family members are separate users, not spaces (later).

## 4b. Onboarding

- A conversation with cards, about 10 minutes to a first useful plan. Every step can be skipped, except that a skipped recovery kit keeps reminding you.
- Steps: sign in (passkey) and "you" core (including home place and time zone) → **save your recovery kit** → what to help with (work and/or personal, life areas) → connect calendar only (Jess calendar created) → weekly windows drawn and adjusted by dragging, all rules soft by default → brain dump by voice **or import** → first plan → default routines on one card (morning brief, weekly review, weekly session with Jess) → one-sentence trust explanation → default spending cap → models (picked from the provider's current list) → backups (create the bucket, optional outside heartbeat, save the updated recovery kit).
- **Recovery kit:** one file with what's needed to restore Jess (the vault key, and later the backup bucket access). Jess explains in one sentence why it matters (without it, your saved connections and keys can't be restored after losing the server), asks you to store it in your password manager and to type a short check code from it. If skipped, an inbox card and the weekly session keep reminding you until it's saved. Whenever its contents change, Jess asks you to save the new version.
- **Import from other assistants:** Jess gives you a prompt to paste into your current assistant (Hermes, OpenClaw…) so it exports everything it has as a zip, in whatever structure it likes, with a README; Jess's analysis figures out the rest. Also imports from Notion, Todoist, Obsidian.
  - The import is treated as untrusted. **Scripts and skills are never copied as they are**: each one is re-evaluated, then dropped (obsolete or covered by Jess), rewritten as a tested script in Jess's shared codebase on the lowest rung that works, or kept as a skill in quarantine. Nothing imported runs until it passes its tests.
  - Scheduled jobs → proposed routines; memory and notes → brain pages marked as imported; rules → draft working agreement; tasks → candidates. You review it all on one screen.
- Works for someone with no system today (brain dump path) as well as for power users.
- Learning month afterwards: conservative capacity, questions saved for weekly sessions.
- No password typed into Jess's chat; nothing sent, booked or deleted during onboarding.

## 5. Capture and triage

- Dump anything: text, voice, forwarded email, screenshot, document (PDF, photo of a paper document), quick capture from phone (works offline, sent when back online). Documents and other outside material go through ingestion (§5b).
- Jess sorts each item: next action, Jess's, together, waiting, scheduled, project, someday, reference, drop.
- Jess shows how it understood each item (what it is, mode, estimate); ambiguous items are never guessed: Jess asks.
- Ambiguous items go into one review card per dump, at most a few questions, each with a default.
- Duplicate check by the thing, not the title.
- No orphans: every captured item ends up slotted, parked, or explicitly deferred.

## 5b. Ingesting outside sources

Capture (§5) handles dumps made of separate items. A **source** is different: one messy piece of outside material (a meeting transcript, an email thread, a document) that can touch several items, projects and people at once. A lunch can cover five topics that affect five projects.

- **Sources are kept, but out of the way.** Every source gets a record: where it came from, when, who was there, and which parts led to which items and notes. The raw content is never loaded into the brain or into an agent's context by default. Items and the brain hold only clean extracts with a link back to the passage. An agent opens the original only to dig deeper, and doing so marks its run as having read outside content (§18).
- **Link or copy, per connector.** Providers trusted to keep the original (Gmail, Drive) are only linked, attachments included. Everything else is copied into Jess's source store when ingested: transcripts from Granola or similar tools, uploaded documents, photos of paper documents, pasted text, and any provider whose history expires. You choose when connecting; Jess suggests a default.
- **Kept forever for now.** Jess has no retention rule yet.
- **Searchable.** When you ask about or refer to a conversation ("what did the banker say about rates?"), Jess searches the sources and answers with a link to the passage.
- **What Jess does with a source:**
  1. Splits it into topics.
  2. Sorts each topic: nothing to do; a fact for the brain (stored as claimed by that source); a task for you; a task for Jess; a promise you made; a promise someone made you (becomes waiting-on with a nudge date); work Jess offers to do (e.g. "research this paper and compare its numbers with your projections?"); reference only.
  3. Matches each topic to what already exists. Updating an existing item, project or person comes first; a new candidate under a project next; a new project last. Most topics are discussions of existing items, and most conversations also surface new items, if only the follow-ups someone said out loud.
- **The source is never the item.** A lunch is where things were said; what comes out of it are updates to existing items and new candidates, each linked back to the passage it came from.
- **One review card per source**, grouped by project, with defaults and batched answers. Topics with nothing to do are shown collapsed so you can rescue one. Work Jess offers that isn't urgent goes to its session backlog (§9a).
- **Trust follows the ladder per source kind:** e.g. once you always accept updates to existing items from meeting transcripts, Jess applies them directly with an undo.
- **When it runs is up to you.** Ingestion runs as routines you ask for ("parse my Granola notes after every meeting", "read my email every evening") or on demand ("go through this transcript"). Ordinary email triage (§14) stays light; full ingestion applies to the sources and threads you choose.
- **Confidentiality works per topic:** a reply to client A that uses topic 2 of a lunch carries only topic 2, not topic 4 about client B (§18).

## 6. Method: built in, adjustable

- Jess runs the productivity method for you; you never "do GTD".
- **Built-in mechanics (code, same for everyone):** one trusted list, next steps, regular review, attention budget for slow-burn work, limit on work in progress, every item gets do / delegate / defer / drop.
- **Method document (prose, user-editable):** how to classify and weigh items (Eisenhower, GTD, your own mix). Ships with a good default. Jess turns it into structured fields; code acts only on fields.

## 7. Scheduling

- **Solver (generic code):** places blocks under constraints, by priority/due with overdue first; rebalance before drop (shorten splittable, move flexible, drop only with your yes); re-solves the whole remaining window in one pass; never in the past; collision-free by construction [hermes §3.3]. Priority always beats keeping the plan stable.
- **One combined view of your time:** every calendar from every account counts, so a personal appointment (and its travel) blocks work planning too.
- **Scheduling policy (yours):** fixed constraints (meetings, booking-link holds, time off), your windows (work hours, deep-work mornings, gaps, breaks) and placement rules (business-hours personal tasks, call blackouts). Common rules come as a built-in vocabulary; unusual ones become small tested Python constraints that Jess writes from your plain-language description. One source for each rule (Hermes had code, memory and prose disagreeing) [hermes §10.6].
- **Time windows (core concept from day one).** Named windows of your time, e.g. business hours, personal hours, deep-work mornings, "Client A days: Mon–Tue". Every item gets its allowed windows by inheritance: space default → project → mode → task override. Projects can also carry caps (e.g. Client A max 16 h/week). Separately, **reachability windows** describe the other side: a bank's opening hours, a call blackout, someone's time zone. The solver only places an item where your allowed windows and their reachability overlap; you see this as one "when it can happen" line per item. Rules attach to classes of work too ("calls only in the morning").
- **Rule strength, so the solver never gets stuck.** Hard (never broken: meetings, the blocked part of time off), firm (broken only with your OK), soft (preferences, cost a penalty). Your windows and rules start soft and you choose their strength. The solver minimises penalties; when nothing fits, it relaxes soft rules first, then asks before breaking a firm one.
- **Urgency from slack, for everything.** Any item with a due date (task, decision, follow-up) gets more urgent as its slack shrinks: due date − now − remaining effort − lead time for what depends on it. One rule for all item types; nothing is left for the day before.
- **Week by week, with a focus that carries over.** Detailed planning covers the current week; the projects you're working on and their weekly time targets carry forward until you change them.
- **Calendar:** Google is the time store. Task blocks live on a separate **Jess calendar** so they never block booking links. Jess's app has its own week view where task blocks are clickable and look different from meetings. Notion Calendar is no longer needed.
- **Travel time is its own block.** Anything with a place gets separate travel blocks before and after, computed from your previous and next location and your mode (bike in your city, transit, taxi). They are written to your main calendar as busy, so nobody can book you while you're on the way, and they move or disappear when the meeting moves. The meeting itself stays a normal calendar event.
- Appointments always beat planned work. Out of office comes from the calendar and fails closed. Calendar reads fail closed. Timezones and summer time handled correctly [hermes §3.4–3.5, §10.3].
- Daily conflict check proposes moves; nothing moves without your yes, except blocks displaced by new appointments, which are reported in one line.
- Every plan change has an undo.

## 7b. Trips and time off

- **Trips.** When Jess sees you'll be elsewhere (a flight or hotel in your calendar, or your phone's time zone changes), it confirms with one card: "You're in Lisbon Mon–Fri: plan in Lisbon time?" Then:
  - Your own windows and routines **follow you** (7:00 brief at 7:00 local); meetings and other people's hours stay in their own time zone.
  - Travel days get lighter planning; errands tied to home wait until you're back.
  - Travel modes switch to the trip's defaults (no bike abroad unless you say so).
  - The trip is a project, so bookings, packing and prep live under it.
- **Time off (out of office): you describe it, Jess turns it into rules.** What's acceptable differs for everyone and every trip: on a ski trip nothing during the day but small tasks in the evening are fine; a beach holiday is different again. So there are no fixed modes.
  - You tell Jess ("off skiing 3–10 Feb; nothing during the day, small things in the evening are OK, client calls only if really urgent"), or Jess spots an out-of-office event and asks you to describe it.
  - Jess shows back the rules it understood in plain words, with a preview of a typical day: what's blocked, when small tasks are allowed and how much, which things may ask for an exception, which routines pause, what can notify you. You correct by talking; nothing applies until you confirm.
  - Anything outside what you allowed never lands in your time off without your yes ("This only fits during your time off: Wed 15:00. Allow?"), and only for the kinds of things you said could ask.
  - If you don't describe anything, time off means fully off: nothing planned, only failures and reminders you explicitly asked for can reach you.
  - Confirmed rules can be saved as a reusable profile ("ski trip", "beach") for next time.
  - Decisions wait for your return unless your rules let them through; invitations are never accepted for you.
  - You come back to a **return briefing**: what happened, what was held, what needs you.
- A holiday abroad is a trip plus time off; both apply.

## 8. Time engine: wakes, not cron or heartbeats

- Everything (routines, follow-ups, slow-burn touches, reminders, joint sessions) has a **next wake time**.
- Recurring items are **series with per-occurrence exceptions** (move or skip just this one), the calendar standard model.
- **Flexible windows:** "Sunday evening to Monday morning, ideally Monday 9:00"; Jess places it inside the window.
- **Conditions:** "when Bob replies", "when the parcel ships"; cheap code checks, Jess wakes only when true. A check remembers the last value it saw, so "the page changed" or "the parcel status changed" needs no AI call; routines whose sources show no change since a successful last run are skipped.
- **Joint sessions wake Jess** at their slot; no polling jobs [hermes §10.7].
- Routine output uses typed results (deliver, silent, progress, failed, needs you), not magic strings. A routine exists only if registered and test-fired [hermes §4].
- **Failures stay quiet but visible:** a failing routine retries with growing gaps; you get one alert per problem, not one per attempt, with a reminder if it lasts; something that needs you stays flagged until it's resolved.
- **Nothing missed silently:** if Jess was offline when something should have run, it runs late while still useful, otherwise it asks you "run now / skip".
- **Jess being down is noticed from outside:** an outside monitoring service alerts you directly if Jess stops checking in or backups stop.

## 9. Delegation: working agreement and trust

- **Kept simple, three parts:** (1) **"How to work with me"**: one plain document, global plus optional per space; method, tone, preferences as sections. (2) **Trust**: a list of action → ask / tell / silent; Jess proposes changes, you tap accept. (3) **Schedule rules**: the windows editor (settings, not a document). Jess drafts and maintains them; you can edit them.
- **Trust ladder** per action and space: ask → ask with a default → tell after → silent. Jess proposes climbing; money and deletion have ceilings it can't propose past. Raising trust on risky actions needs your passkey.
- **One ladder for everything.** The same ladder decides for things you asked for in chat, for routines and for background work; there is no separate mode for background work. Asking for something explicitly doesn't skip the ladder: while an action's rung is "ask", you still get a card, built from the real action. When you accept a kind of action every time, Jess proposes moving it up.
- Approval cards expire and default to no. "Go" on a draft is not "send" [hermes §7].
- **"No" is final.** A plain no kills that action: Jess doesn't propose it again, or a reworded version of it, and the task continues without it or ends as "stopped because you declined…". **"No, because…"** or a correction ("no, cc Anna instead") is a new instruction: Jess revises and shows a new card. Jess can't ask again about the same thing until you've written something since your no.
- **Approvals never hold work hostage.** When a routine or background job needs your approval, the action waits as a card in your inbox and the job ends; it resumes from where it stopped once you answer.
- **What was approved is what happens.** If the thing an approval was about changes before Jess acts (you edited the event or the draft yourself), Jess asks again instead of acting on a stale approval.
- **Jess never raises the same issue twice.** Once you've dismissed something, it comes back only if something material changed (a deadline moved, a new option appeared, a condition changed).
- **Activity**: a simple timeline of what Jess did, each entry opening why it was allowed, cost and "show work". Iterate with use.
- **Stop, three levels, as buttons (chat also works):** pause a routine or schedule (skip next, pause until…, or a whole space); stop current work (running jobs cancelled, nothing new starts, and actions already on their way are refused, pending decisions kept); freeze (all action permissions revoked at once, everything paused).
- **Speech to text** everywhere: mic in the Jess bar, review before send or hold to send; long voice dumps become one capture review card. Transcribed on the server (cloud model by default, self-hosted Whisper as an option); costs visible in Activity.
- Jess never marks your tasks done without telling you; anything it closes is listed for a check.

## 9a. Working sessions with Jess

- Jess works like a human assistant: when it has ideas, proposals or questions that aren't urgent, it doesn't interrupt. It keeps **its own backlog** (proposals, suggested tasks, candidate routines, trust promotions, skill changes) and **schedules a session with you** to go through it, like a 1:1 with your assistant.
- These sessions are items like any other: Jess schedules them in your windows, preps them, and runs them jointly. Their length and frequency adapt to how much is in the backlog.
- Over time, kinds of proposals you always accept move out of the session and become autonomous (trust ladder); the session shrinks as Jess learns.

## 9b. Decisions, chats and items

- **Decisions are screens, not messages.** Each decision is a card built from a fixed set of templates (choose, approve, confirm, fill in), filled by Jess and rendered by code. Richer generative UI can come later.
- **Answers are batched.** Tapping only records an answer locally. A clearly visible commit bar shows pending answers ("3 answers · Send"). Answers commit together on Send, and also automatically when you leave the screen, with an undo, so nothing is lost and you're never blocked. Answers that code can apply (move a block, approve a send) run without any AI turn; the rest go to Jess in one turn.
- **Decide-by times.** Every decision gets a "decide by" before it would become an emergency, and appears in the check-in before that. Jess pushes a notification only when the next check-in would be too late. Same-day calendar conflicts are resolved in the morning brief.
- **Chats are transient; items are durable.** A chat may link to zero, one or several items. An item has an update log (status, knowledge, comments from you and Jess), never the chat transcript. When a chat ends, Jess distills durable outcomes into the linked items and the brain; in a long chat it also does so before older messages get compressed, so nothing is lost on the way. A new chat on an item starts from the item's state, not from previous chats. Transcripts stay searchable in Activity.
- **Chat never waits:** open as many chats as you like; long work started from a chat runs in the background and reports back. Closing the app doesn't stop a reply; reopening shows where it got to.

## 9c. Realistic capacity and coaching

- Jess learns **how much you actually get done**, not how much fits in the calendar. It compares planned vs done per day, per kind of work and per window, and learns how your real effort compares to estimates (per mode and per project), from what happens to blocks and an optional quick "took longer / about right / quicker" in the wrap.
- It separates slips caused by outside events (a meeting added, an emergency) from overcommitment; trips and time off don't count against you.
- The solver plans to your **realistic capacity with a buffer**, not to the free time in the calendar, so the plan stops needing constant rescheduling.
- All of this is computed by scripts (statistics), not by the AI.
- When the numbers drift (chronic slipping, estimates far off, a capacity trend), Jess raises it in your working session and can coach you (coaching is a skill: factual, tied to dated evidence, never shaming).

## 10. Rituals and briefings

- All rituals are routines with defaults offered at onboarding, changed by talking ("I'm off until Jan 6" sets time off, §7b).
- **One briefing for you**, covering everything (work and personal).
- Morning brief (reference sections from Hermes: today, plan, conflicts, slipped, needs you, drafts, waiting, ask me) [hermes §11].
- End-of-day (or start-of-day) wrap: what got done, what slipped with proposed reschedules, first thing next, and the send list.
- Weekly review: Jess does all prep (scores with evidence, capture sorting, slow-burn candidates, drafted objectives); you answer only the decisions; then "plan my week" runs the solver. It opens with last week's focus ("same focus as last week?"). Your deletions of Jess's drafted lines count as feedback.
- Quarterly objectives review: auto-booked, with a prep brief (progress per objective and key result, at-risk items, stalled key results, questions).
- Return briefing after time off (§7b).
- Journal: your template; Jess fills only designated parts and preserves its structure.

## 11. Slow-burn work: your attention is the scarce resource

- Jess's capacity is effectively infinite; yours isn't.
- **Attention budget:** a fixed weekly allowance of your time for slow-burn work (default similar to Hermes's one rot item a week). Jess fills it by age, priority and looming hidden deadlines.
- **WIP limit:** 1–2 slow-burn items active; the rest queue.
- **Jess does everything else between slots** (research, forms, documents) so your slot holds only human steps.
- Items untouched through several reviews are proposed for dropping; leisure is never in this queue [hermes §2].

## 12. Following what you do

- Shared comment thread per item; both of you write.
- Completion detected from signals where possible (email sent, event finished, status change elsewhere), otherwise one-tap "did this happen?" in the wrap.
- Slipped items get reschedule proposals by priority.

## 13. Follow-ups and the send list

- Follow-ups are items with conditions ("chase if no reply by Friday").
- When Jess can't act itself, it prepares and hands off: e.g. a WhatsApp message drafted, one tap opens it ready to send.
- Hand-offs are batched into a **send list** delivered at a time you choose.

## 14. Email and calendar

- **Jess reads all your mail** (no tagging needed): inbox triage that learns what matters, suggested actions, drafted replies in your voice and the sender's language.
- Mail is drafts-only by default, enforced in code by the credential broker and the narrowest scopes available, not by prompt [hermes §9: an unapproved send happened because the token could send]. You can allow sending; every send still goes through the trust ladder.
- Proposes meeting times; preps you before meetings.
- **Labels are for delegation:** "Jess: manage" (Jess handles the thread, drafting replies) and "Jess: follow" (watch for replies, chase when due). Sending still follows the trust ladder, default ask.

## 15. Shared work and files

- Each project has a **files area**: documents Jess writes and maintains (plans, research, comparisons) that you read and comment on.
- **Pointers to outside sources**, e.g. a Google Drive folder shared with Jess with narrow rights, like sharing with a colleague.

## 16. The brain (knowledge)

- Three separate stores: **work state** (items, Jess's database), **knowledge** (people, companies, projects, decisions, notes: the brain), **working agreement** (rules and preferences).
- **One brain** for everything, behind an interface (remember, recall, link, correct, forget) so the engine can change. GBrain indexes it.
- Browsable and editable: the brain is a folder of linked Markdown files (wikilinks, frontmatter). Deep browsing happens in Obsidian on your laptop through a live two-way sync (graph, backlinks for free); Jess's app only offers search, a page view, and "ask Jess to fix this". Your edits are picked up and never overwritten. Files written by Jess are always readable and editable by you (no file-ownership surprises).
- Every page type has a fixed shape: a short summary Jess keeps rewritten, key facts, then collapsed history. People mostly ask Jess; browsing is for checking and correcting.
- **Every fact says how Jess knows it**, and Jess acts on that: **you said it** (strong); **Jess inferred it** (weaker: stays tentative until you confirm it or it comes up again, and is never stated to others as fact); **someone else claims it** (an email, a document, a website: never treated as something you said). Nobody is expected to check sources back; the confidence is what gets used.
- Sources are stored as metadata, not shown or loaded by default; used for conflicts, to keep outside claims separate from what you said, and for the confidentiality check (§18).
- Each fact has one owner system; Jess links instead of copying (e.g. CRM owns contacts). Raw outside sources follow §5b: linked when the provider keeps them, copied into the source store otherwise, never into the brain.
- Facts from outside content are stored as "claimed by source X", never as something you said.
- Correction means deletion, not a "this is wrong" note [hermes §6].

### 16b. Always-on context
Search only finds what something asks for, so a few things are in Jess's mind in every conversation. Two parts, each with a size cap:
- **Your part:** the working agreement ("how to work with me", the method) and the optional soul file. You write and edit them; Jess can propose changes.
- **Jess's part: a core facts page.** A short page (about half a page) of the most important facts about you, kept by Jess, visible and editable by you. When it's full, Jess tidies it (merges, drops what's stale) instead of letting it grow.
- **What goes where:**
  - **Core facts:** who you are, true across all kinds of work, needed by most conversations (name, languages, close people, role and companies, home city and time zone, how you like to be addressed).
  - **Structured rules:** anything the planner or another part of Jess acts on (windows, working hours, travel modes, trust rules). These live in code-readable settings, not in prose.
  - **Working agreement:** how Jess should behave (tone, method, what to ask about).
  - **Skills and scripts:** how to do one specific kind of job (§17).
  - **Brain:** everything else, found by search when relevant.
  - The test: would most conversations go wrong without it → core facts; does code act on it → structured rule; is it how to do a job → skill or script; otherwise → brain.

## 17. Skills and scripts

- **Scripts first.** Anything that can be scripted is a script from the start, never a prose skill first. Skills (SKILL.md, Hermes style, loaded on demand) are only for work that genuinely needs judgment or language.
- **One shared, well-architected codebase.** Jess's scripts live in one Python codebase with shared modules and reuse, not a collection of isolated one-off scripts. Same standards as Jess's own code: linting, type checks, tests. Jess learns its own skills and scripts; this self-learning loop is core to Jess.
- **A code curator** (a routine, part of Jess) keeps that codebase healthy: merges duplicates into shared modules, refactors, keeps dependencies and standards current, and fixes failing tests. It works only on the code Jess writes for you; Jess's own internal code is built and maintained outside Jess (in fact) and Jess never modifies it.
- When something looks repeatable, Jess offers "Make this a script?" (or a skill, when judgment is needed); after non-trivial or corrected work it proposes improvements to the scripts and skills involved.
- **When new work is used for real:** a new or changed script is used only once its tests and checks pass, like any code change; no pull-request reviews for the user. A prose skill can be used straight away but is treated with caution and retired after failing twice; skills that run in routines or act on the world first need a recorded example checked.
- **Learning from outside content stays a draft.** When the work Jess learns from had read outside content (an email, a web page, an import), the resulting skill or script change lands as a draft for review, never live.
- Jess asks only when a new script or skill would let it act on its own on something risky, as a plain-language card.
- A curator also regularly merges duplicate skills, retires dead ones, and pushes stable skills down into scripts (frequency and autonomy adjustable).
- Code Jess writes lives in git, with tests; git history allows "revert what you changed" by asking.
- Installing outside skills is a conversation; they land in quarantine first. Imported skills and scripts are re-evaluated and refactored into the shared codebase, never taken as they are (§4b).
- Skills and scripts are browsable and editable in the app.

## 18. Security

- **Readers** handle untrusted content (email, web, imports) and can't act; they return structured reports.
- **Doers** get only the tools for one approved action and never see raw outside text.
- **Checker**: code rules first; a cheap decision model (e.g. Jev) can block but never approve a risky action alone; uncertain cases go to a stronger model or to you. Inspired by nod's permission check, which sees only your words and the proposed action.
- **Confidentiality, as a general rule:** your private data is confidential by default. Anything going out (an email, a message, a shared document, a form, a web search) may only carry material meant for that recipient: what you wrote for it, the thread it answers, and what belongs to the same project or person. Code tracks where every piece of a draft came from; if it uses anything else (another client's project, personal notes in a work email), the approval card says so and the effect needs your yes, whatever its trust level. Nothing needs marking.
- **Secrets** only in the trusted core, in an encrypted vault built on a standard encryption library (no home-made crypto), like nod's. The vault's key never travels with the backups; you keep a copy in your recovery kit. Other data is backed up to your own trusted bucket without extra encryption. OAuth tokens held server-side; scripts never hold real keys (they get placeholders that are swapped for the real key only on the way to that key's approved websites); nothing secret inside sandboxes.
- **Jess always knows what secrets it holds** (an unencrypted inventory of names, what each is for and how to get it again, never the values). If the vault is ever lost or must be reset, Jess walks you through a reconnect checklist instead of you having to remember everything that was connected.
- Website logins filled by the server, never seen by the AI; where that fails, Jess hands over to you.
- Anything that has read outside content can only propose; every effect asks. **Anything new is untrusted until declared otherwise:** every outside source Jess reads is listed in the technical spec, and a new tool or connector counts as outside content by default.
- **Helper runs are limited by design:** a helper started by Jess can never message you, sign in, pay, schedule anything or start further helpers.
- **Jess checks its own safety setup** at every start (a security self-check) and reports problems as a failure of something you depend on.
- Which AI providers may see your data is your choice, set in your model provider's settings.
- Jess works in its own environment, with its own accounts where free, and narrow delegated rights on yours where not.

## 18b. Connectors

- **Core, built in:** calendar and email, because the product depends on them. Google first; Microsoft 365 (and others) through the same interface later. Not married to any vendor.
- **Any MCP connector:** users add official MCP servers by URL (Notion, Slack, Linear, Todoist…) with OAuth. Per space, the user chooses which of its tools Jess may use. Config in Jess's database, tokens in the vault.
- **Gateways (Composio):** optional for services without a good official MCP; the connect card says plainly that a third party then holds your tokens and sees the traffic. Prefer official MCPs.
- **Web:** research goes through a search API plus page fetching, no browser. A browser is only for website actions. Datacenter IPs get blocked or challenged; Jess never bypasses CAPTCHAs and hands the step to you (live view of the paused browser in the app).
- Connectors are requested when a task needs them, with the exact rights shown in plain words.
- **Connections screen:** a curated catalogue (logos, verified official endpoints) plus "add by address". Flow: pick → plain-language card (what it can read and do, which space) → official sign-in → tool picker with safe defaults (reads on, actions set to ask) → a test call → done. Each connection shows health (working, expiring, broken) with one-tap reconnect. Saying "connect my Linear" in chat opens the same card. It also manages the vault from its inventory: names of stored secrets, what each is for, where they're used, last used, expiry, rotate or delete. Values are never shown.
- **Secrets UX:** never typed into chat. When an API key or login is needed, Jess opens a secure field rendered by the vault; the AI only learns "key saved for X". If you paste something that looks like a key into chat anyway, it is caught and removed before reaching the AI, and Jess offers to move it to the vault. Logins can also be imported from a password manager.
- **Browser provider interface:** local browser in the sandbox, or a cloud browser service (Browserbase, Browser Use, or through Composio). The local browser goes out **direct from the server** (default) or **from your home connection** through a Tailscale exit node on your own computer: free, no third party, sites see your home IP. Per-site rules choose the route; if your computer is off, Jess waits for it by default (or falls back, as you set).
- **Tools settings page:** one place for Jess's built-in tools (web search, page fetch, browser, speech to text): for each, the provider, the network route, what happens when it fails, health and monthly cost, with links to its key in the vault. What each tool may do without asking stays in Trust (one ladder); connected apps stay in Connections.

## 19. Purchases

**Not fully specced yet;** payments will be specced later. Research notes collected for that work (how nod binds a payment approval to the whole checkout, total checks before paying, never storing the security code, never retrying an interrupted payment, test cases) are in `spec/backlog/payments-notes.md`.

- Configurable per working agreement: Jess prepares the cart and you pay; Jess buys after approval; Jess buys alone under a limit with a dedicated low-limit card.
- Jess must be able to complete a purchase end to end when allowed.
- **Wallet connector, agent-friendly from the start.** Payment is a connector type with one flow: Jess proposes a purchase mandate (item, merchant, max amount), you approve it on a code-built card, then the wallet pays within exactly that mandate. Providers plug in behind it: (1) manual (you pay; v1), (2) a virtual-card issuer with an API (single-use or per-merchant cards with limits), (3) card-network agent payment programs and protocols (Mastercard Agent Pay, Visa Intelligent Commerce, Google's AP2) as they become available to individual agents. Bank 2FA / 3-D Secure stays as your final check unless a provider supports pre-approved agent mandates. Card numbers never reach the AI.

## 19b. Views strategy

- A few versatile views rather than many special ones: **list**, **graph on a timeline** (dependencies laid out over time, Gantt-like, with unscheduled items in a side lane), **week**, and the **item page**. No board view.
- Every view filters by space, project, life area, owner, status, window, goal. Filters can be saved, or created by asking Jess ("show me Home stuff").
- Dedicated dashboards (e.g. per life area) are built only once they prove useful.
- **Week view** uses your Google calendars' own colours for familiarity; task blocks are outlined and clickable, travel is hatched, windows show as faint background bands, time off and trips are shown as bands across the days, with a slack strip per day.
- **Desktop first, fully usable on the phone.** Every screen works on the phone in some form; the phone shows a day view by default instead of the week.

## 19c. Technical decisions

Resolved in the technical spec (`spec/technical/`): architecture, vault, models and providers, checker, brain, browser and search, speech to text, wallet, scheduler, time engine, trips and time off, notifications, API and front end, file ownership, monitoring, CI, import, storage and backups, connectors. Remaining open points are listed there under "Backlog and spikes".

## 20. Build order

- Milestones, their order and the stretch goals are in `plan/00-implementation-plan.md`. Voice, design system and mockups are settled first (design gate) before implementation.

## 21. Budget

Two different things, kept apart. **The budget hasn't been discussed in depth yet;** ideas waiting for that discussion (per-task spend check-ins, a per-run ceiling a run can't raise, helper runs drawing from their parent's budget, a budget stop that keeps the partial result) are parked in `spec/backlog/budget-notes.md`.

**Compute budget** (AI models, transcription, search, browser services):
- One ledger for every cost, tagged with space, project, item, routine and model.
- Monthly cap, enforced before any call; warnings at 80% and at the cap; you can still talk to Jess to raise it.
- Optional allowances per space, project or routine; anything without one draws from the global cap.
- A discreet, always-visible meter in the app (e.g. "€34 / €60" next to the space switcher); tapping it opens the breakdown.
- Cost shown per task, routine and chat, plus a "where it went" breakdown in Activity.
- Not now: cost estimates on routine creation, per-task spend check-ins, anomaly breaker (later if needed).

**Purchase budgets** (real money):
- Budgets can be attached to anything (a project, a life area, a domain like fashion) with any period (month, year, one-off), e.g. "fashion: €2,000/year".
- Several budgets can apply to one purchase; the strictest wins.
- The payment method's own limits (e.g. a virtual card's monthly cap) are known to Jess but enforced by the bank, which remains the real enforcement.
- Jess tracks spend against budgets from receipts and card transactions.
- **Purchases are system records, not memory:** each purchase is stored with its mandate, merchant, amount, date, the budgets it counts against and its receipt, so budgets and history are exact and queryable.

**Model choice:** the model is chosen per kind of job (classification, triage, planning, research…) and for interactive chats, with a switch available mid-chat. Visible and adjustable; picked at onboarding from the provider's current models, never hard-coded.

## 22. Channels and notifications

- **Home is the Jess app** (installable, desktop and phone) with push notifications.
- **Only these can notify you:** a decision whose deadline would pass before your next check-in; a failure of something you depend on; something you explicitly asked for at a time ("remind me at 5"); your check-in times; working sessions with Jess starting. Everything else waits in the inbox for your next check-in.
- **Quiet hours** follow your windows and your current time zone (§7b); held notifications go out when they end. During time off, only what your time-off rules let through reaches you. A **daily cap** (default 5) limits interruptions; reminders you asked for don't count.
- Notifications that come close together are grouped into one. If the app is open on a device, you see it there instead of a push on every device.
- Every notification opens its card directly; "less of this" teaches Jess, and Activity can tell you why you were pinged.
- **Doors in, not homes:**
  - Email: Jess reads your mailbox directly; an optional "Jess" label turns a thread into a task. An own address for Jess stays optional.
  - Slack, several workspaces, each bound to a space (DMs and threads map to chats, decision cards as Slack messages; Jess only posts where you asked). Slack DM can also be an extra notification channel.
  - Discord as a stretch goal, not built at first. No unofficial WhatsApp clients.
