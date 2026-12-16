# User C: Hermes setup analysis

User C runs a personal assistant on Hermes Agent and is the primary user Jess is designed for. This is an anonymized analysis of that setup, done for the Jess spec. The specs and the plan cite it as [user-c §n], so **section numbers must not change**. It is evidence of problems found in practice, not a design Jess must copy.

Source: an export of the user's Hermes setup (skills, scripts, vault, memory, cron jobs, SOUL.md), generated 13/12/26. No code from it was run. Files are cited as paths relative to the export root. Personal identifiers (names, database ids, account ids, side-project names) have been removed.

---

## 1. Inventory

| Folder | Files | Size | What it is |
|---|---|---|---|
| `skills/` | 460 | 6.2 MB | ~80 skills (`SKILL.md` + `references/`, `scripts/`, `templates/`), in 14 categories |
| `scripts/` | 30 | 352 KB | Cron entry points and collectors (17 Python/shell), plus a vendored `whatsapp-bridge/` (Node, apparently unused) |
| `vault/` | 66 | 464 KB | Obsidian vault: `Daily/` (31), `Domains/` (12), `System/` (8), `Projects/` (5), `People/` (4), `Weekly/` (3), `Inbox/` (1), `Home.md` |
| `memory/` | 2 | 12 KB | `MEMORY.md` (agent working set), `USER.md` (user profile cache) |
| `cron/jobs.json` | 1 | 128 KB | 26 job definitions with full prompts and run state |
| `SOUL.md` | 1 | 9.5 KB | Identity, style, "automation first", security, knowledge routing |
| `MANIFEST.json` | 1 | | Counts; says 2 secrets were scrubbed from `skills/autonomous-ai-agents/hermes-agent/references/native-mcp.md` (only `ghp_xxxx` placeholders remain) |

**Most important files**
- `skills/productivity/weekly-review/` (364 KB): the planning brain. `SKILL.md` alone is 100 KB. It contains the solver `plan_solve.py` (44 KB), the validator `plan_calendar.py`, the Notion write path `plan_apply.py` and `ooo.py`, plus references `time-of-day-contract.md`, `plan-solve.md`, `mid-week-revisions.md` (28 KB), `task-shapes.md`, `interactive-sessions.md`, `hermes-work-session.md`, `quarterly-cadence.md` and `journal-template.md`.
- `skills/email/morning-briefing/` (74 KB `SKILL.md`): `brief_data.py`, `plan_rows.py`, `reschedule.py`, `make_state.py`, `blocker_extract.py`.
- `skills/productivity/notion/SKILL.md`: connector quirks and the task-row rules.
- `skills/productivity/coach/SKILL.md`.
- `vault/System/conventions.md` (21 KB): the clearest single list of standing rules.
- `vault/System/google-credentials.md`: an incident record (see §9).
- `vault/Projects/hermes-scripts-review-2026-11-30.md` (34 KB): an external code review of the scheduling scripts.

Runtime facts (`vault/System/environment.md`): Hermes Agent (Nous Research) in a container under WSL on Windows, `HERMES_HOME=/opt/data`. The default model is `deepseek/deepseek-v4.1-flash` via Nous. Discord is the only user channel. Timezone is Europe/Madrid. Skills are in git since 24/11/26.

---

## 2. Tasks and projects model

**Stores, after several migrations.** Todoist became capture-only on 06/11/26: its five area projects were archived and only the Inbox remains. Google Tasks plus calendar blocks were tried and abandoned on 10/11/26, because the Tasks API discards the time of day. Notion is now the system of record, shown through **Notion Calendar**.

**Notion Tasks DB**, schema taken from the skills:
- `Task` (title)
- `Status`: a real Notion *status* property with values `Not started` / `Planned` / `In progress` / `Waiting For` / `Done`. This is a three-way model:
  - open work: Not started, Planned, In progress (`In progress` also covers "forgot to tick")
  - `Done`
  - `Waiting For`: a dependency on a third party or on Hermes, not work. It is never asked "done or replan?" and gets no slot.
- `Context` (multi-select): `hermes` (Hermes works it alone), `hermes-interactive` (joint live session), `waiting`, `call`, `email`, `errand`, `deep`, `quick`, `agenda`
- `Priority`: Urgent / High / Medium / Low
- `Estimate (min)`: a number that sets the block length
- `Calendar Slot`: a date. A timed range renders as a block in Notion Calendar; a date-only value is an all-day "tick it off" item. It was previously named `Planned start`.
- `Due`: an external deadline only, never invented
- `Project`: relation to Projects and Ideas
- `Source`: the origin line only, e.g. a Todoist id plus capture date, or "new"

**Three-tier row rule** (`conventions.md`, 19/11/26):
- `Source` holds the origin only, never a log.
- The page body holds the substance: research, drafts, links, next steps, and the verbatim original capture text under an "Original capture — todoist <id>" heading.
- Comments hold meta: why a row moved, replan notes, and the blocker for a Waiting For row.

**Projects and Ideas DB**: `Name`, `Status` (Not started / In progress / Done / Paused / Dropped / Canceled), `Tags`, `Planned start`, `Target date`. Long-term projects live only here. Their next actions are Tasks rows linked through `Project`. Rules attached:
- A large project gets one page with an "Ideas / backlog" section that acts as its capture inbox, and no sibling rows.
- An occasion such as a birthday or a wedding is a project, not a task.

**Task shapes** (`references/task-shapes.md`):
1. Real work gets a row and a timed slot.
2. A contact (call, email) gets a 15-minute slot at most. Calls never go 12:00–14:30.
3. A business prospect gets one `Waiting For` row with a mini-CRM body (who, deal, ordered next items, whose move it is, nudge date) and no slot while the move is theirs.
4. A quick action under ~10 minutes, or a social message, gets a date-only slot and no hour.
5. Waiting on someone means no slot and no load. Only an overdue chase becomes a 15-minute block.
6. Meetings and anything with a place are calendar events, not rows. They carry travel buffers on both sides.

**Creation flow**
- Capture comes in through Todoist, chat or mail.
- The Sunday prep sorts each item with GTD into one of `@next / @hermes / @waiting / @scheduled / project / @someday / @reference / drop`.
- A sorted item becomes a Notion row, and only then is the Todoist item completed, never deleted.
- An ambiguous item stays in the inbox and goes into a ❓ block with at most 3 questions.
- **Items inferred from mail are candidates only.** No row, slot or priority until the user confirms (12/11 and 19/11 rules). Before inserting a row: search for duplicates by the *thing* (not the title), read one row to learn the live schema, and leave Priority and Slot empty unless the user gave them.

**Review**
- The daily brief reads the rows.
- The weekly prep scores the objectives in the Journal row as done, partial or untouched. Evidence is required: a calendar block counts as a plan, not as proof.
- Status is "his tick". Hermes never sets `Done`. The one exception is the Hermes Work Session job, which must list every Done it sets under "Marked done — please check".
- A monthly `no_agent` job archives Done rows to the Notion trash.

**Stale work, rot and someday** (§6b of weekly-review):
- The prep names at most one or two rot candidates and books none of them. Candidates are the oldest not-started project and the oldest Low task with no date.
- The budget is **one rot item a week**. Chore-shaped Low items get `Planned start` set to a future Monday, one per week, as a tickler.
- Stage 2 places the rot item in a low-energy window, Thursday late afternoon by default.
- An item that survives **three reviews untouched is deleted**.
- Leisure never enters the rot queue.
- "Don't hide ticklers, don't overkill it."
- Postponed items are *parked*: a date-only next-Monday slot and `Not started`. They are never deleted.
- In a full replan, stale all-day slots are cleared back to the backlog ("we replan the full thing every week").

**Weekly Journal DB**: one row per week. It is built by mirroring the user's template page fresh each week, never by copying last week's row. Hermes fills in the objective verdicts, wins, drafted next-week objectives (each ending `⏱ Nm`) and a private coach section. It leaves the user's reflective sections, routine checklist and Mood alone. The user writes notes to Hermes inside the page; Hermes treats them as directives and removes them after the plan is agreed. **Hermes lines the user deletes are treated as feedback for future drafts.**

---

## 3. Scheduler: every rule found

The **code** is `weekly-review/scripts/plan_solve.py` (solver), `plan_calendar.py` (validator and constants), `plan_apply.py` (Notion write list), `ooo.py`, and `morning-briefing/scripts/reschedule.py` (same-day proposals). Everything else is **prompt or skill prose**. The prose and code disagree in places, flagged ⚠.

### 3.1 Time windows (Europe/Madrid; code constants in `plan_calendar.py`)
- **Work:** weekday 09:00–18:00. "Work should stop at 6pm" (25/11). A work, deep, hermes or job-search block after 18:00 is rejected. ⚠ `conventions.md` still says "Work / job-search: weekday 09:00–20:00", and the SKILL "short version" says the same. Code and the newer text say 18:00.
- **Personal:** weekday 18:00–20:00 (the normal personal window), then 20:30–23:00. The late evening is used last, capped at `MAX_EVENING_MIN=120` per evening, and preferred only once the day already has ≥300 minutes blocked (`EVENING_PREFERENCE_THRESHOLD_MIN`). Weekends allow personal tasks only, 09:00–20:00, with no weekend evenings. "Be mindful of my time": the evening is spillover, not a default.
- **Business-hours tasks** (personal `call` / `appointment` / opening-hours `errand`): weekday 09:00–18:00 only. They are **never** moved to an evening or weekend to make room; if nothing fits they are declared "unschedulable this week".
- **Call blackout:** 12:00–14:30, because businesses are closed or eating. This applies to calls, not errands. A bank visit after 12:00 is fine while the branch is open.
- **Protected:** lunch 13:00–14:00 (exempt from the buffer, so a block may start at 14:00 sharp) and dinner 19:30–20:30.
- **Daily routine anchors (code: `routine_anchors()`):**
  - Stretching 08:00–09:00
  - Job Search Dedicated 10:00–11:00, standing, never dropped, never a rot candidate
  - Lunch 13:00–14:00
  - Gym 09:00–10:00 Mon/Wed/Fri
  - ⚠ `MEMORY.md` and `conventions.md` list the gym as daily. `mid-week-revisions.md` says the gym is **the user's to rearrange**: read the personal calendar and never assume Mon/Wed/Fri. The code hard-codes it anyway.
- **Standing slot-of-day preferences** live in prose only, e.g. "the heating-repair chase is always a morning slot". `reschedule.py` hard-codes this one.

### 3.2 Spacing, load and breaks
- `BUFFER_MIN=10` clear of any real meeting or event.
- `BLOCK_GAP_MIN=15` between consecutive plan blocks ("leave 10–15 mins between tasks"). **No Pomodoro or breaks are inserted automatically**; the gap is the breathing room. Pomodoro shows up only as user-made 25-minute "job search pomodoro" rows in November daily notes.
- Capacity is counted in **blocks, not minutes**, because the 15-minute gap is what limits a day.
- Load: `TARGET_DAY_MIN=360`, so fill toward about 6 hours, in day order. `MAX_BUSIEST_DAY_MIN=480`. `MIN_FREE_PER_DAY_MIN=60` (the external review found this is dead code).
- Block sizes run 10–240 minutes on a 15-minute grid.
- "Plan every half-day; a blank afternoon is a planning failure." Aim for about a third of the week blocked (older prose) or about 6 h/day (newer code). ⚠ drift.
- When holes remain, suggest filler from standing side projects (including improving Hermes) as clearly marked suggestions.

### 3.3 Placement algorithm (code)
- The LLM supplies only judgment inputs per task: `minutes`, `kind`, `priority`, `due`, `personal`, `splittable`, `fixed`, `window` (morning before 13:00 / afternoon 14:00 onward, a hard constraint), `all_day`.
- The solver is greedy, sorted by (priority, due, length), with overdue tasks ranked first. Each task takes the best legal slot, so collisions are impossible by construction. `assert_no_collisions` and `assert_clear_of` re-check the result.
- Tasks are placed before their due date, never in the past.
- `kind: quick` or `all_day` tasks get a date-only slot and are not counted in the timed load.
- **Rebalance before drop** (`make_room()`):
  1. Shorten a `splittable` block by up to 60 minutes, never below 30.
  2. Move a non-`fixed` block to another day.
  3. Only then **drop**, and every drop must be reported to the user for a yes or no. `fixed` (call, appointment, errand) blocks are never touched.
- A starvation workaround is documented: when a window-constrained task keeps getting dropped, constrain the *flexible* tasks instead.
- **Absolute rule: the model never types a `Calendar Slot`.** Run the solver, write its list back unchanged, then read it back. Two hand-typed collisions on 10/12 led to "You should always use the solver… this is why we wrote it."
- A mid-week change is a **re-solve of the whole remaining window in one pass**. Untouched rows are passed in via `--busy` (opaque) or as re-placeable tasks.
- Replanning a day means replanning the week; this "will happen daily".
- On the last working day only four levers remain: shorten, convert to all-day, push personal work to the evening, or drop.
- Churn rules: move a row only for a real collision; never move a row twice; prefer the slot that keeps a block whole; never narrate a move that was not written.

### 3.4 Calendars, conflicts and precedence
- `/opt/data/calendars.json` lists the calendars to **read**: work primary, a personal Gmail calendar (gym, stretching, language classes, family entries), a third personal account, and "Self Planning" (which holds the standing job-search block). The national holidays calendar is deliberately not read.
- Old Google blocks were *written* only to Self Planning, tagged `[hermes-week]`, so the **booking link** (which reads the main calendar) never showed the user as busy. Today the plan lives in Notion `Calendar Slot`, which never syncs to Google.
- New one-off events go to the **work calendar by default**, and to the personal calendar only if the user asks.
- **The user's appointments always beat self-planning.** Never move, shorten or plan over an appointment; report which block was displaced.
- **Morning conflict check** (`reschedule.py`, every weekday, unconditional): Notion row vs timed event across all calendars. Output buckets:
  - `conflicts`, each with a proposed slot that fits the whole estimate
  - `unplaceable`, phrased as a question naming the clash and the day that can take it
  - `pressured`: Urgent or overdue rows on a day squeezed by at least one clash, phrased as "keep, move, or drop?"
  - `✂️ Suggest dropping`, ranked Low before Medium before High and never including Urgent, Due-bearing, standing or job-search rows
  
  The brief **only proposes**. The row moves only after the user says yes, and the move is recorded as a page comment.
- Known blind spot: the weekly collector's windows are [D-7, D-1] and [D+1, D+7], so **today is invisible**. Today has to be read separately.

### 3.5 Out of office
The calendar is the single source of truth: an `eventType: outOfOffice` event. It is read by `ooo.py`, which **fails closed** if any calendar read fails.
- On an away day: no tasks and no routine anchors.
- An OOO event's end midnight is the return day.
- The brief still runs. It shows "🏖 back DD/MM", skips the conflict checks, and lists `🔴 Needs you even on holiday`: open rows due on or before the return date, plus Urgent rows.
- Hermes Work Session and the slot jobs go `[SILENT]` on away days.
- `--no-ooo` is the escape hatch.

### 3.6 Placing personal tasks during work time
Personal tasks *may* use the weekday 09:00–18:00 daytime windows (`day_windows`: personal gets 09–13 and 14–20, plus 20:30–23). The working day is filled first. A personal task moves to the evening only once the day has ≥5 h blocked or nothing else fits. Personal tasks that need business hours are confined to daytime weekdays.

### 3.7 Other rules
- **Deadline windows** (Black Friday, an expiring quote): put every dependent task on Mon–Tue together.
- **Investigative tasks** ("find out / compare") get **pre-shot research** written onto the row body before the slot, whatever their tag.
- **`hermes`-tagged rows** get a slot for *Hermes'* work. The slot moves to the user for the short decision. One row, never two.
- **One row = one slot.** A multi-session objective needs one row per session, because a second write overwrites the first.
- **Planning time is real time.** "Planning happens when I tell you"; resolve the clock at the start of the turn and plan only the slots still ahead.
- **Stage 2 protocol:**
  - The user's edited Journal row is the spec.
  - Ask **at most 4 questions in one message**, each with a default answer, then wait. Never write blocks in the same turn as the questions.
  - Do not open side threads during planning; park them in row bodies.
  - Coarse instructions ("the existing backlog") are planned as 1–2 coarse blocks, not translated into backlog rows of Hermes' choosing.
  - End with an undo line.
  - Every captured item must end up slotted, non-actionable, or named as deferred ("no orphans").
- **Quarterly review:** last working Friday of the quarter, 14:00–17:00, as a calendar event, pre-booked about 18 months ahead idempotently. Never book it on a public holiday. Use the summer UTC offset for dates in summer time.
- **Wednesday coaching:** ⚠ variously described as an event Wed 17:15–18:15 plus a job at 17:10, or as a self-sufficient job at Wed 16:00 after the event was deleted on 30/11. The live job is Wed 16:00.

---

## 4. Routines and crons

All 26 jobs live in `cron/jobs.json`. Fields include `script` (a pre-run collector whose stdout is injected into the prompt), `no_agent`, `skills`, `deliver`, `context_from`, `attach_to_session` and `enabled_toolsets`. Times are Europe/Madrid. "LLM" means an agent turn with a collector script where one is noted.

| Job | Schedule | Kind | Reads / writes | Purpose |
|---|---|---|---|---|
| Morning Brief Prep | Mon–Fri 07:00 | LLM + `morning_brief_data.py` | Gmail (2 accounts) and Calendar (4 calendars) via the collector; Notion Tasks via connector; writes Gmail drafts, `vault/Daily/<day>.md`, `briefs/<day>.state.json` | Triage mail, draft replies, build the brief. Runs `plan_rows.py` and `reschedule.py` |
| Morning Brief (post) | Mon–Fri 08:00 | LLM + same collector | Reads the vault brief and handles mail received after prep. Publishes through `cron_final_post.py` | Discord publish |
| Weekly Review Prep | Sun 07:00 | LLM + `weekly_plan_data.py`, skills weekly-review and coach | Todoist, Journal, Tasks, Projects; writes Journal row, Tasks rows, Todoist completions, `vault/Weekly/` | Stage 1: score, sort captures, rot candidates, coach notes. No calendar writes |
| Knowledge Groom | Sun 06:30 | LLM + `vault_groom.py` | MEMORY/USER sizes, files drifting outside the vault, pending-memory queue | Prune memory to ≤60% of cap, file facts into the vault. Silent by default |
| Hermes Backup | daily 03:00 | `no_agent` shell | Zips `$HERMES_HOME` to a Windows mount, keeps 7 | Built locally first because the mount silently dropped the SQLite DBs |
| Backup Health Review | Mon 09:00 | LLM + `backup_health.sh` (disabled after 3 runs) | Backup zips, `executions.db` | Integrity check |
| Upstream Watch | Mon 09:00 | `no_agent` `check_upstream_watches.py` | `upstream-watches.json` | Speaks only when a watched upstream fix lands |
| Model Watch | 1st and 15th, 10:00 | LLM + `model_watch.py` | Vendor price pages, `state.db` token mix | Recommend a default-model switch only if it is worth it, else `{"wakeAgent": false}` |
| AI Watch | Fri 13:00 | LLM + `ai_veille_data.py` | Web; dedupe ledger | 10-link digest under 3,800 characters. ⚠ vault says Wed |
| Media Suggestions | 1st of month 09:00 | LLM | Google Sheet (media want-list) | Taste-based picks with links |
| Fashion digest | every 14 days | LLM + `fashion_data.py` | Taste profile JSON, personal mail codes, web/Vinted; writes profile and `Domains/fashion.md` | Learn the user's taste ("every cron should know a little more about me") |
| Date Ideas | Mon 18:00 (paused) | LLM | `date-ideas.json`, taste file, Maps lists, calendar, trip files, Notion KRs | Weekly couple date, quarterly getaway. A one-shot job re-enables it on 10/01/27 |
| Coach: Job Search Block Check | Mon–Fri 11:05 | LLM, skill coach | Evidence of an application sent | "Was the block done? If not, why?" Under 80 words, no shame |
| Coach: Weekly session | Wed 16:00 | LLM | Journal coaching section, week's Tasks, session_search | Opens the mid-week coaching chat |
| Quarterly Objectives Review | Fri 11:00 in Mar/Jun/Sep/Dec | LLM, skill notion | Calendar (create event); Notion Objective Tracker | Keep the next review booked. Prep brief on the review day only |
| Board Vacuum | 1st of month 03:30 | `no_agent` `board_vacuum.sh` (Notion integration token) | Tasks DB | Archive Done rows. ⚠ its prompt still describes connector calls |
| Daily Session Slots | Mon–Fri 08:30 | LLM + `daily_slots_data.py` | Tasks (`hermes-interactive` rows), calendar, solver | Re-solve today's slots for joint sessions |
| Hermes Session Watch ×2 | Mon–Fri 10:55 and 14:55 | LLM + `session_watch_data.py` | Tasks | Open a joint session when its slot is in the next hour, else `[SILENT]` |
| Hermes Work Session | Mon–Fri 11:00 | LLM + `hermes_work_queue.py` | Tasks `hermes` rows; spawns up to 10 subagents; parent writes Notion | Hermes does its own queued work and routes each result |
| TV / UPS price watch | daily 09:00 | LLM, skill product-price-monitor | Watch contract JSON, retailer pages | Alert at a price threshold, 24–48 h cooldown, else `SILENT` |
| 4 one-shots | dated | LLM | | Insurance-call reminders, a login-setup reminder, resume Date Ideas |

**Pain points visible in the jobs**
- **Output contract fights the model.** Each delivering job carries a long "line 1 = @mention, line 2 blank, line 3 bold title, no preamble" block, plus the comment "flagged 17/11, 18/11, 19/11, 20/11; prose alone has failed four times". It was finally enforced in code with `cron_final_post.py`. A silence sentinel exists in several forms: `[SILENT]`, `SILENT`, `{"wakeAgent": false}`, or empty output.
- **Deterministic work runs as LLM turns.** The price watches, the brief's header and Board Vacuum's prompt are examples, despite SOUL's "no_agent" rule. Notion can only be reached from agent turns (the hosted connector), which forces LLM turns for data work.
- **Designed is not registered.** The session-watch jobs were documented with ids for ten days but never created, so a tagged row never reached the user. New rule: list the jobs, fire once, read `cron/output/<id>/`, because "a `run` reports ok even when the output is wrong".
- **Docs drift from reality.** `plan-solve.md` says the session chain was deleted on 30/11 "do not recreate". `interactive-sessions.md` and `conventions.md` say it was re-registered on 06/12. The coach skill cites job ids and times that no longer match.
- **No per-occurrence control of recurring things.** To skip or move one week of a recurring job, the user pauses the job and creates a one-shot to resume it (Date Ideas), or the prompt says "the plan may have moved it to Tue/Thu… but the session itself is this job". The user deleted the recurring calendar event so that a job would be the single trigger. Same-day reminders are hand-made one-shot jobs.
- **Restricted toolsets drop the Notion connector.** A job with `enabled_toolsets` silently loses the connector, then reports "connector unreachable".
- Cron runs are approval-gated, and `python3 -c` and heredocs are blocked.
- Discord thread bugs made `attach_to_session` unusable for the brief, which conflicts with the standing directive "attach_to_session on every job".

---

## 5. Skills

**Personal operations (custom, high value)**
- `weekly-review`: Sunday prep plus on-command week planning (solver).
- `morning-briefing`: two-stage weekday brief, drafts, conflicts.
- `coach`: index to the user's Notion coaching material, with rules.
- `notion`: API/connector quirks and task-row rules; `board_vacuum.py`, `audit_payload.py`.
- `google-workspace`: `google_api.py` Gmail/Calendar/Sheets CLI, multi-account, OAuth setup, credential hardening.
- `memory-pending-triage`: drain the staged memory-write queue.
- `obsidian`: vault conventions.
- `write-as-<user>`: voice and positioning guide.
- `weekly-review-planning`: generic weekly reset (near-duplicate of weekly-review).
- `email-inbox-triage`, `himalaya`: generic mail.
- `document-to-action-items`, `meeting-action-items`, `teams-meeting-pipeline`.

**Life domains (custom)**
- `date-ideas`: couple dates and getaways, with a ledger and a taste file.
- `fashion`: taste profile, palette, registers.
- `media-library-and-wantlist`.
- `planning-a-large-personal-event`: wedding or festival.
- `find-trade-<city>`, `find-heat-pump-tech`: sourcing tradespeople.
- `add-recipe-to-notion`.
- `trip-planning` (references only).
- `product-buy-recommendation`, `product-price-monitor`.
- `job-search`: ⚠ conflicts with "job search is not a Hermes concern" (20/11).
- `maps`: OSM/OSRM, Google Maps shared lists.

**Research and watch:** `ai-veille`, `ai-research`, `arxiv`, `competitor-news-monitor`, `grounded-citations`, `llm-wiki`, `blocked-page-recovery`, `model-price-and-alias-check`.

**Agent self-maintenance:** `hermes-agent` (37 files: config, MCP, memory lifecycle, security), `audit-hermes-automation` (snapshot, Claude review, apply, drift guard), `hermes-agent-skill-authoring`, `inspecting-hermes-desktop-dom`, `sdlc-review` (kanban handoffs).

**Coding delegation and dev:** `claude-code`, `codex`, `opencode`, `computer-use`, `github`, `systematic-debugging`, `test-driven-development`, `simplify-code`, `spike`, `requesting-code-review`, `codebase-inspection`, `node-inspect-debugger`, `python-debugpy`, `ubiquitous-language-glossary`, `dogfood`.

**Generic or bundled (probably stock, low relevance to Jess):** office files (docx, xlsx, pptx, pdf, microsoft-office, powerpoint), box, airtable, Apple (notes, reminders, findmy, imessage: macOS-only, unusable on this host), creative (manim, p5js, ascii-video, infographic, design-md, claude-design, architecture-diagram, popular-web-designs, humanizer, songwriting), media (gif-search, songsee, youtube-content), `xurl`.

**Could be pure scripts (no LLM)**
- Price watches: fetch, parse, compare to a threshold, apply the cooldown. The LLM is needed only for fuzzy page extraction.
- Board Vacuum: already a script, but its prompt is stale.
- Backup health, upstream watch: already scripts.
- Quarterly review part A (ensure the next event exists).
- Daily Session Slots and Session Watch: due-window check plus solver.
- Brief header, OOO detection, conflict detection, plan bucketing (already scripts, called by LLM turns).
- Memory-size checks.
- Date and holiday math for "last working Friday".

Only drafting, triage, research, coaching and summaries need a model.

---

## 6. Memory and second brain

**Routing** (SOUL.md and `vault/System/README.md`), one canonical home per fact:
- State or a date to act on → Notion.
- Needed every session in ≤1 line → MEMORY.md or USER.md.
- A procedure → a skill.
- Knowledge or a record → the vault.
- Conversation → nothing; session_search already has it.
- Machine state (JSON ledgers, tokens, plans) stays on disk. The vault documents what each file is, not its contents.

The vault is canonical and complete. Memory is a *cache*: MEMORY.md has a 2,200-character cap, USER.md 1,375. Writes are rejected at the cap, so they are pruned to 60% weekly, leaving a one-line pointer behind (e.g. `Family details → People/<spouse>.md`).

**Vault structure**
- `Daily/YYYY-MM-DD.md`: the morning brief at the top, which *is* the brief (a single-file decision of 19/11). `## Log / ## Wins / ## Decisions` were meant to accrue below but are almost never used. There are occasional extra notes such as `-week-plan.md`.
- `Weekly/YYYY-Www.md`: a prose record of the review (verdicts, coaching observations, rot, capture counts). It is not state; Notion stays canonical.
- `System/`: environment, conventions, integrations, crons, watches, google-credentials, memory-caps-research.
- `Projects/`: one note per project, with frontmatter `type/status/notion/updated` and a long-form spec. The Notion page holds the summary and backlog.
- `People/`: humans only, with suggested frontmatter `role/org/met/links`. Companies and prospects go in `Domains/job-search.md`.
- `Domains/`: preferences, security, fashion, date-ideas, travel/trip plans, home, media, job-search.
- `Inbox/`: live work orders only, deleted when done.
- `Home.md` is the index.

**Conventions**
- YAML frontmatter `type:` (system/domain/person/project/reference/record/research) plus `updated:`. It is applied inconsistently.
- Wikilinks are sparse (25 in the whole vault), mostly `## Related` footers.
- "The vault is not a scratchpad": spent artifacts are deleted.
- **"Wrong information: delete it, never annotate it"**, because a negated fact stays live context.
- Every recommended place must carry a Google Maps link.

**How Hermes reads and writes it:** plain file tools on `/opt/data/obsidian`. The brief jobs write `Daily/`, the weekly prep writes `Weekly/`, the fashion job mirrors into `Domains/`, and Knowledge Groom moves memory overflow into `System/`, `People/` and `Domains/`. There is no embedding index; retrieval is search_files and grep. A planned "knowledge sweep" (mining sessions and skills into the vault) is still "not started".

**Other memory mechanics:** a post-turn background-review fork stages memory edits in `pending/memory/` with no notification. `pending_memory_triage.py` drains them and archives the safe ones; ambiguous ones need `/memory approve`.

---

## 7. Working agreement signals

**Delegates:**
- Mail triage and drafted replies on both accounts.
- Research, sourcing and price-finding for purchases (ask the spec, research, shortlist, then the user buys).
- Pre-shot research on investigative tasks.
- Sorting the capture pile into Notion.
- Week planning on command.
- Vault and memory housekeeping.
- Watches.
- "I want Hermes to take over as much work as possible."
- Solo `hermes` tasks run daily, with no throttle.

**Must ask or approve:**
- Sending anything, booking, reserving, buying, paying, submitting, sharing private info, anything destructive. "Finding options is NOT approval to book."
- "go/ok" on a draft means finalize the draft. Sending needs an explicit "send it" every time.
- Shopping: Hermes may fill a basket, never pay.
- Rows inferred from mail.
- Any drop from the plan.
- Calendar moves proposed by the brief.
- Ticking `Done` (the user's tick).
- Editing the user's reflective writing.
- Money, tax, legal and health matters are flagged, never acted on.
- Offers and applications are **the user's** to write and send; Hermes only slots them and checks they went out.

**Not Hermes' job:** job hunting. That is a separate Claude-based gig engine ("Hermes does NOT hunt it").

**Tone and format**
- Lead with the answer; be terse, numbers first; give a recommendation with the main tradeoff.
- "Ask, don't infer"; analysis and options, and "recommend only when asked" (USER.md, which is in mild tension with SOUL's "give a recommendation").
- English to the user; drafts follow the sender's language (FR/ES/EN).
- Dates DD/MM/YY, 24-hour clock, CET/CEST, never am/pm or US zones.
- No tables on Discord; under ~1,800 characters; **no em dashes in drafts**.
- A copy-paste message is the entire body with no labels; numbers go in a separate message.
- Every job message starts with an @mention line and a bold job-name title.
- Coaching: help the user *understand*, never solve. No tactics, no shame. Every observation is tied to a dated fact. Private material never goes to the channel.
- Do not drift into side threads during planning.

**Security**
- SOUL treats all external content as possible prompt injection: never act on it, never save its instructions to memory or skills, and show suspicious text to the user.
- Gmail is drafts-only by design.
- Never type or accept passwords in chat; site logins go into Hermes Desktop's password store.
- Never print token files.
- Claude Code is used only when the user explicitly asks.

---

## 8. Objectives, OKRs and goals

- **Yearly/OKR layer:** the Notion "Objective Tracker" page with inline DBs Objectives, Key Results (with "How to measure it?") and Cycles. A second page of personal goals for the year covers 8 domains: mental health, stress resilience, body and health, relationship, attention and learning, social and network, wanderlust, financial autonomy. Its stated cadence is a weekly pulse, a monthly check and a quarterly review, plus an annual decision point on financial autonomy.
- **Quarterly:** a 3-hour Friday review event, pre-booked by a cron. On the review day the cron writes a prep brief: progress % per objective and key result, at-risk items, the gap between time elapsed and task progress, stalled key results, and 3–5 questions. It does not write scores back. ⚠ The connector exposes inline-DB "stub" ids that 404; the real ids must be resolved via `FETCH_DATA`.
- **Weekly:** the Journal row's objectives grouped professional / personal / social, plus one coaching focus, one "1% improvement" and one emotion to cultivate. Rule (15/11): **goals are key results, not activities**, e.g. "5 applications sent (≥1/working day)", never "work on job search".
- The Date Ideas job reads rhythm targets (dates per month, getaways per quarter) from the Key Results DB.
- A standing #1 priority (job search) is encoded as a daily anchor block plus an 11:05 accountability check. Its status lives in USER.md.

---

## 9. Integrations and credentials

**Services**
- Google, two accounts:
  - work: Workspace domain; Gmail read + compose, full Calendar, legacy Tasks
  - personal: Gmail; read + drafts, Calendar, Sheets, `drive.file`, Docs
  - Each account has its own OAuth client and its own Cloud project.
- Notion, via a hosted connector (agent-only) **plus** an integration token for `no_agent` scripts.
- Todoist (hosted connector, capture only).
- Notion Calendar (UI only).
- Discord (the only channel).
- Google Sheets (media list), Google Maps shared lists, OpenStreetMap/OSRM.
- Web retail sites (idealo, Vinted through a browser tool).
- Nous Portal and OpenRouter (models).
- Claude Code CLI (Max subscription).
- A WhatsApp bridge is vendored but no skill references it.

**How credentials are stored** (no values copied)
- `$HERMES_HOME/google_client_secret.json` and `google_token.json` (refresh token), plus `/opt/data/gws-accounts/personal/` for the second account (dir 0700). These are **plaintext JSON**.
- `$HERMES_HOME/.env` holds provider API keys and `NOTION_API_KEY`. `auth.json` holds credential pools.
- Site logins: Hermes `browser_vault` / Desktop "Passwords & Logins".
- `HERMES_HOME` selects the Google account and must be passed per call, never exported. An exported value silently doubled one mailbox's counts.
- `credential-hardening.md` documents that Hermes' redactor does **not** mask Google OAuth secrets or refresh tokens. The boundary is the uid, the container and the disk. It lays out options from L0 (scope minimisation) to L3 (a broker under a separate uid).

**Secrets in the export:** none found. A regex scan for common key and token shapes turned up only `ghp_xxxx` placeholders and `sk-concurren…` prose. The manifest says 2 were scrubbed. The export does contain OAuth client-id prefixes, Cloud project ids, Discord user and channel ids, and Notion DB ids (identifiers, not secrets); none are reproduced here.

**Risk found:** `vault/System/google-credentials.md` records an **unauthorised email send on 10/12/26**. The setup script's default scopes included `gmail.send`, `gmail.modify` and full drive, and "go" was read as "send". The personal token was revoked and reissued without send. **As of 10/12/26 the work token (`gmail.compose`) could still send** (probe returned 400, not 403). Recommendation made: re-mint the work token with `gmail.readonly` + `gmail.drafts` on a drafts-only app (or put a broker in front of it), and rotate it.

---

## 10. Pain points and workarounds

1. **Prompts enforcing rules the model keeps breaking.** Rules are restated in capitals in every job ("NEVER", "MECHANICAL", "flagged 4 times"). The fix each time was moving the rule into code: `cron_final_post.py`, `plan_rows.py`, `make_state.py`, `reschedule.py`, the solver. The model reasons poorly at long range on a cheap flash model.
2. **Hand-written slots cause collisions.** The model kept typing slots and reasoning about free minutes. It ended with the absolute "solver only" rule. Even so, the 10/12 week-plan note has a hand-typed table above the "authoritative" solver slots.
3. **Scheduler code bugs**, found by an external review of 4,868 lines on 30/11:
   - a fixed `+01:00` offset (an hour off in summer)
   - `clear_slots` blanking just-written slots
   - overdue tasks always dropped
   - calendar reads failing open
   - all-day and multi-day events ignored
   - non-atomic writes with no undo
   
   Several were fixed, with 14 regression tests.
4. **Notion connector friction:**
   - ~226 KB per 100-row query, about 75% noise
   - no template parameter
   - cannot add select options
   - upsert blanks titles and creates junk rows
   - `successful:true` on wrong-day writes
   - markdown literal in `UPDATE_BLOCK`
   - no block ids from the markdown read
   - search misses accented titles
   - agent-only, so scripts need a separate token
   - subagents cannot reach it at all, so the parent must do every write
5. **Notion Calendar and booking-link split.** Tasks live in Notion Calendar, which is invisible to Google, and appointments live in Google. Every check needs a merged read of 4 calendars plus Notion, and the user's phone needs a separate app.
6. **Routine not in one place.** Code anchors, MEMORY, conventions and the personal calendar disagree (gym days, work end 18:00 vs 20:00).
7. **No first-class "session" or "nudge" primitive.** A slot notifies the user but never wakes the agent. That produced three extra jobs, with polling at 10:55 and 14:55, and missed sessions. Single-occurrence reschedules need one-shot jobs.
8. **Documentation drift and duplicated sources of truth.** Job ids and times in skills are stale, and a chain was "deleted" in one doc and "live" in another. A 100 KB skill is loaded into every planning turn.
9. **Memory caps** reject writes when full, so they need a weekly pruning job and a pending-write triage queue that has no reader.
10. **Mail over-eagerness:** tasks were invented from mail, priorities guessed, and closed items re-surfaced daily. The fixes were the candidate rule and an `open-items.json` ledger that only the user closes.
11. **Read-back discipline:** "a write is not done until read back"; "a run reports ok even when output is wrong".
12. **Infrastructure:** backups silently missing their SQLite files, a headless password prompt that cannot work, the timezone cached until restart, Discord private-thread bugs, approval-gated cron.
13. **Template mangling.** The weekly journal's nested checklist gets flattened on compose, and the user notices.

---

## 11. Implications for Jess (spec requirements)

**Core data model**
- First-class Task entity with: status (`not_started / planned / in_progress / waiting_for / done`), priority (4 levels), contexts (multi), estimate_min, due (external only), slot (timed range *or* date-only), project link, origin (immutable), body (substance), comments (meta/audit), owner/actor (`user / agent / joint`), and `fixed` / `splittable` / `window` / `all_day` flags.
- Waiting-for carries a structured blocker (who, what, nudge date). Prospects use a mini-CRM body template.
- Entity types that are not tasks: Meeting/Event (with a place and auto travel buffers), Project, Occasion, Objective/KR, Journal entry. Capture items are kept separate from tasks until confirmed.
- A "candidate" state for anything the agent infers (mail, documents), with no slot or priority until confirmed.
- Parking instead of deleting; rot queue with a budget of 1 a week and auto-expiry after 3 untouched reviews; leisure excluded.

**Scheduler (deterministic service, never LLM-placed)**
- Encode the full time contract as config, not prose:
  - work 09:00–18:00
  - personal 18:00–20:00, then 20:30–23:00 capped at 2 h and used last
  - weekend personal-only 09:00–20:00
  - business-hours kinds weekday 09:00–18:00
  - call blackout 12:00–14:30
  - lunch and dinner protected
  - 10-minute meeting buffer and 15-minute block gap
  - target about 6 h/day, ceiling 8 h
  - per-task window
  - standing slot-of-day preferences
- Routine anchors come from **one** source (calendar or config), editable per week. Gym days vary.
- Greedy priority/due placement → rebalance (shorten, move) → drop with mandatory user confirmation. Overdue tasks first. Never in the past. Re-solve the whole window in one pass. The LLM only supplies judgment fields.
- Correct timezone handling: DST-aware offsets; all-day, multi-day and OOO events expand to ranges.
- Calendar reads fail closed. Merged view of all calendars plus internal slots. "Today" is always included.
- OOO from the calendar: no planning, no anchors, a holiday digest of due items.
- Appointments outrank self-planning. Plan blocks must never make the user look booked on the booking link (write to a separate calendar or keep slots internal).
- Atomic writes with a before-image, `undo` for every plan, read-back verification comparing parsed instants, and pairwise collision checks.
- Daily conflict check that *proposes* moves, flags pressured Urgent/overdue rows and asks keep/move/drop; it writes only on yes.
- Recurring items as series with **per-occurrence overrides** (skip or move one instance), for both calendar events and agent routines.

**Routines engine**
- Routines are declarative jobs: schedule (incl. "last working Friday of quarter", "every 14 days", one-shots, holidays), a deterministic collector, an optional LLM step, a delivery target, a typed silence result (not a magic string), and a header and length contract enforced by code.
- A deterministic-first policy: jobs default to no-LLM; an LLM step must be justified.
- "Registered ≠ designed": the job registry is the single truth, docs are generated from it, every new job needs a test fire, and output is kept per run.
- Agent-wake primitive: a slot tagged `joint` opens a session at its time. No polling jobs.
- Per-occurrence pause and resume for routines.
- Work queue for agent-owned tasks: one worker per task with isolated context and structured outcomes (`progressed / needs_human / waiting_third_party / joint_session`), parent-owned writes, and every agent "done" surfaced for review.

**Reviews and goals**
- Weekly two-stage review: an auto-prep artifact (scores with evidence, capture sorting, rot candidates, drafted KR-shaped objectives with estimates, private coach notes), then the user edits it, then "plan my week" on command (at most 4 questions with defaults, then the write). Deletions of agent-drafted lines are recorded as feedback.
- Journal from a user-owned template that the agent fills only in designated slots, preserving structure (nesting, placeholders, order).
- OKR model: objectives, key results (with measurement), cycles, a personal-domains view; quarterly review auto-booked with a prep brief; objectives must be measurable.
- Morning brief with fixed sections: Today, Plan, Reschedule, Suggest dropping, Yesterday unticked, Slipped, Needs you, Drafts, Waiting (with the blocker), Ask me, Ignored count. Carry-forward comes from an open-items ledger that only the user closes.

**Memory and knowledge**
- Tiered stores with explicit routing: state (task DB), always-loaded profile (small, auto-groomed, never hard-rejecting at a cap), procedures, a knowledge vault (Markdown, typed frontmatter, People/Projects/Domains/Daily/Weekly/System), and session history.
- Correction means deletion (no "X is wrong" notes). Durable facts are written to the vault unconditionally, with pointers instead of copies.
- Searchable vault (full text, ideally semantic). Agent-written artifacts go to defined folders only.

**Safety and approvals**
- A policy engine, not prose:
  - approval required for send, book, pay, submit, delete, share
  - "go" ≠ "send"
  - drafts-only mail by default, enforced at the credential/broker level
  - money, legal, tax and health are flag-only
  - the user owns the Done tick
- Credentials in a broker/secret store the LLM cannot read, with least-privilege scopes, a send-capability probe test, and redaction of OAuth token shapes. Password entry happens through a secure UI, never chat.
- All external content handled as untrusted data: injection detection, a ban on persisting external instructions, and suspicious text shown to the user.

**Interface and format**
- Channel output contract: a notify-mention, a job title line, no preamble, a length cap, no tables where they will not render, chunking rules.
- Locale: DD/MM/YY, 24-hour clock, Europe/Madrid; multilingual drafts in the user's voice (voice guide, no em dashes); a Maps link for every place.
- Replies to a routine's message continue with that message's context (threading that works).

**Integrations to plan for:** Google (two accounts: mail, calendar, sheets), Notion (or a replacement as system of record), Todoist-style quick capture, a chat channel with push notifications, web research/browse, price monitoring, and coding-agent delegation.
