# Jess — Implementation plan (milestones)

Status: first pass, 14/12/26. Updated 15/12/26 to place the items added to both specs after the source-code review of nod, Hermes and OpenClaw (reasons in [decisions.md](../spec/decisions.md)); see decision 13. Breaks the full scope of [features/](../spec/features/00-overview.md) [features §n] and the technical spec in [technical/](../spec/technical/00-overview.md) [tech §n] into ordered milestones. A detailed planner turns each milestone into GitHub issues in separate sessions; this file settles **order and scope** so that the planner can unroll it to the end without reopening those questions.

## How to use this plan
- **The design gate (D) comes first** and is human work: voice, design system and mockups are settled before any UI issue is created. Issues with no UI can be created and built earlier.
- Milestones are then built **in order**. Each one lists what it depends on; nothing depends on a later milestone.
- Each milestone has: **Goal**, **Depends on**, **Spikes first** (if any), **Scope** (with spec references), **Onboarding and settings** (what it adds to the wizard and to Settings), **Done when** (exit criteria).
- The spec is the source of truth for *what*; this plan is the source of truth for *when*; the design gate's outputs are the source of truth for *how it looks and sounds*. If the planner finds a spec point no milestone covers, it goes to the milestone whose dependencies it shares, and this file is updated.
- Scope lists are complete for the milestone, not a menu: everything listed is in, everything under "Stretch" is out.

## First use
**First use is the end of M11** (D52): by then Jess has the calendar, planning, chat, capture, the security core, the brain, email (reading, sorting and drafting), notifications and the daily routines. Before first use, a milestone is complete when its tests and exit criteria pass, not when someone could live with it. The rules this sets for code are in the root [AGENTS.md](../../AGENTS.md), Critical Rules, section 3.

**First use is not 1.0.** The owner declares 1.0 after using Jess for a long time, once it is stable. Until then anything may break when it makes Jess better, stored data included (D104): migrations may still be rewritten, and expand/contract isn't required (D42).

## Decisions settled in this plan
1. **Design before code.** Voice, design system and mockups of the core screens are done and signed off (gate D) before any UI issue is created; work with no UI doesn't wait for it. Screens that D doesn't cover get a mockup as the first task of the milestone that introduces them.
2. **Full scope, no shadow mode.** Jess is built as the complete product, not as a migration of an existing Hermes setup. Shadow mode is removed from both specs: Jess always plans onto its own Jess calendar and task system, and every effect goes through the trust ladder with conservative defaults (ask), so there's nothing to shadow.
3. **Onboarding is built early, as a framework.** M1 delivers the wizard (a conversation of cards, each step skippable) and its first steps. **Every later milestone that adds something needing setup ships its own onboarding step and its Settings page** in the same milestone. The owner sets up their own instance through it at first use.
4. **Containers arrive when first needed:** `jess` and `postgres` in M0, `secrets` in M3, `brain` in M9, `sandbox` and `egress` in M11b, `home-exit` in M14 (optional), `claude-bridge` in M21. The Compose network layout of [tech §1.2] is designed in M0 so later containers slot in without rework.
5. **Decision cards come first (M1)**, because onboarding, approvals and capture review all use them. Push notifications come later (M11); until then cards wait in the inbox.
6. **No effect leaves Jess before M8.** Until then, Jess only writes its own database, its Jess calendar and travel blocks. M8's effects are on your own calendar events; mail drafts start in M10.
7. **Provenance from the first model call.** `run_sources` is recorded from M6; the confidentiality check is enforced from M8 (items, projects, threads); brain links ("same person or organisation") extend it in M9.
8. **The solver ships without AI (M5).** Items entered by hand can be planned before any model is wired. AI-filled fields (mode, estimate…) arrive with capture in M7.
9. **Capacity starts conservative.** From M5 the solver plans to your daily limit rule (D85); from M16, capacity is learned from the first answers, with no learning month (D202).
10. **Time-zone modes from the start, trips later.** Every series, window and reminder stores its zone mode (follows me / fixed) from M2, resolving "follows me" to the home zone; trips change the current zone in M17. Out-of-office events mean "fully off" from M5; described time-off rules come in M17.
11. **In the main plan (not stretch):** Slack, browser actions with live-view handoff, the Claude subscription bridge.
12. **Stretch, after the end of this plan:** listed at the bottom; not designed for beyond keeping the interfaces in the spec open.
13. **Placing the 15/12/26 additions** (each in the milestone that already owns its area):
    - **Security self-check** (`jess doctor --security`) starts in M0 with the checks that exist then, and every later milestone extends it with its own; **no insecure defaults** is part of the definition of done.
    - **Vault hardening** (associated data, key-check row, key file checks, never a new key over existing data, allowed hosts in the inventory) in M3, when the vault is built.
    - **Wake failure policy** (preflight, backoff, one alert per incident, sticky "needs you", `progress` result, gentle restart) and **conditions with saved state** in M2.
    - **Leases and fence tokens, parked runs for background approvals, the stable/per-run context with its cache test, the capped human part of always-on context, flush before compaction** in M6, with the harness.
    - **Declines, target re-checks, the untrusted-source list, untrusted-text markers and the invariant tests** in M8. **Placeholders, per-run isolation and hardening** in M11b, the **sub-run denylist** in M14 (D116).
    - **Fact confidence and the core facts page** in M9, with the brain; GBrain's comparison with a plain Postgres baseline in the M9 brain spike.
    - **"Never raise the same issue twice"** in M11, with the notification gate (on the card, D161).
    - **Scripts first, the script library and the code curator** in M12, which is rewritten around them.
    - **Payments** stay unspecced until they are specced; that spec is a prerequisite of M19. **Budget** ideas stay parked; M6 builds the compute budget as currently specced.

## Definition of done (every milestone)
- CI green: ruff, type check, pytest, migrations up and down (expand/contract from 1.0), front-end type check and Vitest, image build [tech §1.17].
- New behaviour has tests at the right level; anything the security model depends on has a security test, and any new rule no run may break gets an invariant test [tech §1.17].
- **No insecure defaults:** every new security-relevant setting ships in its safe position, and the security self-check covers it [tech §1.18; features §2].
- **UI built from the design system's components and tokens, matching the signed-off mockups; all copy follows the voice guide** (gate D).
- The nightly end-to-end suite (fake Google, fake MCP, Playwright on the PWA) is extended to cover the milestone's main flow, once that suite exists (M4).
- Every write goes through the command layer (change sets, undo, Activity) [tech §2.1].
- Onboarding step and Settings page for anything that needs setup (decision 3).
- A released image that the host updater installs and can roll back [tech §1.10].

---

## D — Design gate: voice, design system, mockups (human work)
**Signed off by the owner on 17/12/26:** [voice guide](../brand/voice.md) with its [wording](../brand/voice-patterns.md), [design system](../design/DESIGN.md) and mockups (`web/design/mockups.html`).
**Goal:** every screen and every sentence Jess shows comes out right the first time, because the look, the components and the voice are settled before code.
**Depends on:** the specs.
**Who:** the project owner, with Claude helping draft. Not issues for the factory; the factory consumes the outputs.
**Scope:**
- **Voice guide** (Jess speaking as itself; distinct from drafts written in the user's voice):
  - Principles: terse, lead with the answer, numbers first, no personality or role-play by default, never shaming, "asks little" [features §1–2; [decisions.md](../spec/decisions.md) §Visual direction].
  - Patterns with examples for: replies and "stopped because…" (including "stopped because you declined…"), decision cards (each template), approval cards (including the confidentiality flag and "this changed since you approved, approve again?"), notifications (each of the five kinds), briefings and wraps, onboarding steps, empty states ("nothing needs you"), errors and failures (one alert per incident), undo lines, Activity entries, missed-while-offline cards.
  - Locale: English UI; dates, times, amounts and the first day of the week in the browser's locale (D49); how plain-language rules and windows are phrased back.
  - Word list: the user-facing terms from the glossary [tech, Glossary] and which internal terms never appear in the UI.
- **Design system:**
  - Tokens, type, spacing and motion: settled in [DESIGN.md](../design/DESIGN.md) (D37, D43 to D45).
  - Components: decision card templates (choose, approve, confirm, fill in), approval card, item row, item page parts, chat message with "show work", capture review card, inbox card, budget meter, space switcher, Jess bar with mic, week-view blocks (Google colours, outlined Jess blocks, hatched travel, window bands, trip and time-off bands, slack strip), timeline-graph nodes and edges, connection health row, secure secret field, notification, fact confidence marker (stated / inferred / claimed).
  - Logo (the android, on the right of the header, D37), wordmark (lowercase "jess") and app icon, with a version that reads at 16 px.
  - Desktop and phone rules (day view on the phone, what collapses).
  - Recorded so the front end can implement it as tokens and a component library in M0–M1.
- **Mockups** of the core screens, desktop and phone: onboarding wizard (main steps), Today and Inbox, chat, item page, list view, week view, timeline graph, capture review, approval with confidentiality flag, Activity with "why", Connections and secrets, Settings (schedule rules editor, trust, tools), time-off confirmation with the typical-day preview, brain page and search, core facts page, notification.

**Done when:** the voice guide, design system and mockups are signed off by the owner, and stored with the project (docs, or Claude artifacts linked from a project doc), so that every UI issue can point at them.
**Can run in parallel with D:** everything in M0 that has no UI, and the Google account tests of M4.

## M0 — Bootstrap and platform
**Goal:** a repo that builds, tests and ships an empty Jess to a VPS that updates itself safely.
**Depends on:** D, for its front-end baseline only.
**Scope:**
- Bootstrap tasks 1–3 [tech, Bootstrap]: diff fact's FastAPI backend against the owner's FastAPI template and backport; create the `jess` repo from it; onboard it into fact with the CI pipeline adapted from [tech §1.17] to what fact provides.
- Backend conventions section written after the template update [tech, Backlog].
- Stack baseline [tech §1.11]: FastAPI, SQLAlchemy 2 + Alembic, Pydantic v2, procrastinate, uv, ruff, pytest; API and worker as two processes of one image; health endpoints.
- Front-end baseline: React + Vite PWA, installable, with the tools of D51; **design-system tokens and component library implemented from D**, with a component gallery page used in reviews. Built so a theme can override it: cascade layers, role-named tokens for every value (including durations used in JavaScript), readable class names, state in attributes [DESIGN.md, Themes; tech §1.19].
- Compose file with `jess` and `postgres`, the network layout for all future containers, per-container CPU and memory limits [tech §1.2, §1.8].
- Host install script (Python) [tech §1.11, Bootstrap 4]: Tailscale, Docker Compose, the `jess` host user and group, `/srv/jess/` layout with setgid and umask rules, UID/GID into `config/.env`; a review of the server with optional fixes [tech §1.9, §1.13–1.14].
- File ownership: images run under any UID; CI test that files written from each container come out owned by `jess` and group-readable; the updater's ownership check and repair [tech §1.14].
- Release to GHCR and the **host updater** on a systemd timer: drain, snapshot (everything an update can change), pull, signature check, health check, rollback; auto mode (ask mode lands in M1 when the app exists) [tech §1.10].
- Migrations policy: up and down on a real PostgreSQL in CI; expand/contract is checked from 1.0 (D42) [tech §1.10, §1.17].
- **Security self-check, first version** (`jess doctor --security`): run by the updater at every start and after every update, and in CI against the Compose file; checks shared-folder permissions and that the tailnet is the only listener. Later milestones add their checks [tech §1.18].

**Onboarding and settings:** none yet (no app).
**Done when:** a fresh VPS runs the install script, starts Jess, and a new release is picked up overnight; a deliberately broken image is rolled back automatically; the component gallery matches the design system; the security self-check flags a deliberately opened public port.

## M1 — Core data, app shell, decision cards and onboarding frame
**Goal:** the user can sign in, set up spaces through the wizard, and manage items by hand with undo and Activity.
**Depends on:** M0.
**Mockups first** (decision 1), drawn with the owner and signed off before any UI issue: signing in again; Settings pages for you, spaces, devices, theme, and updates with their approval card. Work with no UI doesn't wait. **Signed off by the owner on 20/12/26**, with the item page's More menu and labels (`web/design/mockups.html`).
**Scope:**
- Access: tailnet only, passkeys (WebAuthn) with `jess setup-code` on the host (short-lived, single use, locked after a few wrong tries; also the way back in, D54), printed by the installer; httpOnly sessions, the list of devices and passkeys, CSRF header [tech §1.9].
- Data: `users` with row-level security, `spaces`, `items` with every facet as a typed column, `item_links`, `labels`/`item_labels`, `waiting_on`, `measures`/`measure_readings` (tables only), `blocks` (table only), `item_events`, `body_revisions`, `settings` [tech §2.1–2.2, §2.6].
- Command layer with change sets, undo and the Activity timeline (basic) [tech §2.1, §2.7; features §9]. The fence-token check is added in M6, when runs exist.
- API: REST with idempotency keys on every write; one SSE events stream per open app; OpenAPI → generated TypeScript client with TanStack Query [tech §1.16].
- Presets as UI over facets (task, project, goal, objective; routine and follow-up come with the time engine in M2); state vs status; origin immutable [features §3; tech §2.2].
- App shell, with each navigation entry added by the milestone that builds its screen (no Jess bar before chat in M6): list view (basic filters), item page (body, labels, update log, comments), Activity, Settings, space switcher; desktop first, usable on the phone [features §19b].
- **Decision cards:** typed templates (choose, approve, confirm, fill in) rendered by fixed React components; expiry defaulting to no; one-tap answers with undo, queued in IndexedDB while offline; answers applied by code where possible [features §9b; tech §1.16, §2.4 `decisions`].
- Inbox (cards waiting for you), shown in-app only.
- **Shortcuts and formats:** keyboard shortcuts on every list and card, and the one formatter for dates, times and amounts [features §19b; tech §1.16].
- **Themes:** the user's CSS and assets in `data/theme/`, served after Jess's own styles; upload, preview with a 15-second return, keep, on and off, `?theme=off` [features §23; tech §1.19].
- Offline: app shell and last-seen Inbox read-only (Today in M5); queued decision answers [tech §1.16] (capture queue in M7).
- Updater **ask mode**: approval card in the app [tech §1.10].

**Onboarding and settings:** the wizard framework (card-based steps, skippable, resumable, re-enterable from Settings; steps and features added by a later release arrive as one Inbox card); steps: sign in with passkey, "you" core (name, home place, home time zone), what to help with (work and/or personal, life areas as labels) [features §4b]. Settings: spaces, labels, devices and passkeys, update mode, theme, keys and formats.
**Done when:** a user completes the first wizard steps on a fresh instance, creates projects and tasks in both spaces, undoes a bulk change, and answers several cards offline that apply when back online; a theme that hides the whole page goes away by itself after a preview, and with `?theme=off` once kept.

## M2 — Time engine
**Goal:** anything can have a next wake time, and routines run exactly once, on time or knowingly late.
**Depends on:** M1.
**Mockups first** (decision 1), drawn with the owner and signed off before any UI issue: on the item page, Repeat (both kinds, and what a missed one does), Remind me (at a time, or when another task is done), a repeating task with its past and next occurrences, moving or skipping one occurrence; in the Inbox, a reminder, a late reminder, the missed card and a failure alert; in Automations, a reminder, a routine not tried yet, moving one occurrence, pausing until a date and a paused space. Work with no UI doesn't wait. **Signed off by the owner on 20/12/26** (`web/design/mockups.html`).
**Scope:**
- `wakes` table; worker loop with `FOR UPDATE SKIP LOCKED`, sleeping to the next wake (≤60 s) and woken by `LISTEN/NOTIFY`; each wake claimed once, with its run recorded and its job queued in one transaction; none claimed during the update pause; a run interrupted by an update or a crash runs again under the late-wake rules [tech §3.1].
- `runs`, holding script runs from now on (M6 adds model and agent runs to the same table) [tech §2.4].
- Typed results (`deliver`, `silent`, `progress`, `failed`, `needs_you`); a routine exists only once registered and test-fired; output kept per run [tech §3.1; features §8].
- **Failure policy** [tech §3.1]: preflight before a run (routine marked blocked with one alert); transient failures retried with backoff (30 s → 1 min → 5 min → 15 min → 60 min), then the next scheduled time; failures grouped by a normalised error signature into **one alert per incident**, raised on the second failure in a row, reminded once a day, silent once acknowledged; `needs_you` and blocked results stay flagged across later quiet runs until progress or success. Alerts are Inbox cards (push in M11).
- **Gentle restart:** agent wakes start about 2 minutes after the worker is up; only a few catch-ups run at once [tech §3.1].
- Recurring series [tech §3.2, §3.10; features §3]: **on a schedule** (RRULE with local time and **time-zone mode**, follows me / fixed) or **after it was last done** (D55); month ends and summer time as tech §3.2 says; `occurrences` with per-occurrence exceptions (skip, move, change), generated a few weeks ahead; flexible windows (earliest, ideal, latest); for your own tasks, **still needed** or **skip if missed** per series (D56).
- Conditions framework: registered code checks with polling interval, optional deadline and **a small saved state per condition** (returning `{fire, state}`), so changes are detected in code; first checks: item status changed, a time passed [tech §3.3] (mail and calendar checks arrive with their connectors).
- **Skip when nothing changed:** the framework for skipping a routine whose sources' change markers are all unchanged and whose last run succeeded; markers are added by each connector (Calendar in M4, Gmail in M10) [tech §3.1].
- Late wakes: late limit per kind, run-once-late, grouped "missed while I was offline" card expiring to skip [tech §3.4].
- **Reminders** on any item, at a time or on a condition with a deadline, as Inbox cards with Done, In an hour and Tomorrow (push in M11); always delivered, however late (D57) [features §3].
- Stop, first part: pause a routine (skip next, pause until…, pause a whole space), with reminders you set still arriving [features §9]. Stop for a chat turn or a running job comes with M6.
- Script-only routines as the first rung of the ladder [features §2]. No routine of Jess's own ships in M2: the first are backups and the restore test (M3); M2's tests register their own.
- The routine and follow-up presets in the UI [features §3]: your repeating tasks stay in Projects; routines, follow-ups and reminders are in Automations.

**Onboarding and settings:** the Automations screen (list, pause, skip next, test-fire), without costs, "Change it" and Stop, which come with their milestones [features §9]. Repeat and Remind me on the item page.
**Done when:** a weekly routine with a moved single occurrence fires correctly across a summer-time change; a routine due during a 3-hour outage runs late or produces one missed card, never twice, and a reminder due during it arrives once, late; a routine failing 10 times in a row produces one alert, not ten; a task due every 2 years and done 3 months late keeps its next date, and one due 12 months after it was done moves by those 3 months.

## M3 — Vault, recovery kit, backups and heartbeat
**Goal:** secrets are safe and the instance survives losing the VPS.
**Depends on:** M2.
**Scope:**
- `secrets` container: encrypted store in `vault/`, master key as root-only file mounted read-only, service credential for `jess`; the reason it is a separate container written into the code's docs [tech §6.1, §1.2].
- **Vault encryption** [tech §6.1]: XChaCha20-Poly1305 with associated data (PyNaCl), a random nonce per value, each value bound to `(vault version, user, connection, secret id, kind)`; a key-check row to tell a wrong key from damaged data; key file checks at every start (owner, mode, regular file, `O_NOFOLLOW`); refusal to generate a master key when encrypted values exist (start in "vault can't be opened" mode instead).
- Broker skeleton: credential injection proxy with per-connection allowlists (used by every connector from M4 on) [tech §1.5]. Its first user is the off-site copy (D63); `egress` and placeholders are M11b's.
- **Secret inventory** in Postgres (name, kind, connection, space, scopes, **allowed hosts**, created, last used, expiry, how to get it again); secure input fields rendered by the vault; values never shown [tech §6.1; features §18b].
- Master key rotation script [tech §6.1].
- The vault joins the updater's pre-update snapshot [tech §1.10].
- **Recovery kit:** generated with the master key, versioned and dated, written only on the host by `sudo jess recovery-kit` (D62), check-code confirmation, inbox reminder card while unsaved, regenerated when contents change [tech §2.8; features §4b].
- Data repo `data/` (`brain/`, `skills/`, `files/`, and the existing `theme/`) created, commits tagged by area (`brain:`, `skill:`, `script:`, `files:`, `theme:`) [tech §1.13].
- **Backups:** wal-g local tier with 7-day retention, nightly vault snapshot and data-repo git bundle, hourly off-site copy by `secrets` (D63) to any S3-compatible bucket through the S3 API only, a setup guide for R2 and B2 (D65), the first to use the shared guide [tech §5.6], no file uploaded twice, a write and read test at setup (D74), size watch with the cleanup decision card [tech §2.8].
- Restore levels 2–4: roll back to a time (passkey, swap, 7-day undo), `sudo jess restore` for a new machine (D64), start without the vault plus the **reconnect checklist** built from the inventory [tech §2.8].
- Monthly restore test on the host: a systemd timer runs `jess restore --test` [tech §2.8; D64].
- **Outside heartbeat:** "Jess alive" ping from the worker only when its checks pass, backup ping after each off-site copy, ping addresses as settings that `secrets` keeps (D82) [tech §1.15].
- Settings → Backups status (last local and off-site backup, size).
- Security self-check extended: vault and master-key file permissions, no secret in any container's environment except `secrets` [tech §1.18].

**Onboarding and settings:** recovery kit step; backups step (bucket and key in a secure field, size threshold, test object, optional heartbeat, its addresses in ordinary fields, save updated kit) [features §4b]. Settings → Backups, Connections → Keys and logins (the secrets of no connection, such as the bucket key) [features §18b]. Settings → Connections after a restore: the reconnect checklist.
**Done when:** on a second VPS, `sudo jess restore` with the recovery kit brings back Jess within an hour; a restore with a wrong master key starts Jess and shows the reconnect checklist; R2 refuses deleting a recent backup; a vault value copied into another row fails to decrypt; deleting the key file never produces a new key over the old vault.

## M4 — Google and the calendar mirror
**Goal:** every calendar from every Google account in one busy view, and a Jess calendar Jess can write safely.
**Depends on:** M3, and the Google account tests, done on 01/01/27 ([google-setup.md](../research/google-setup.md), section 9).
**Scope:**
- Google OAuth: a Personal app per personal account, an Internal app per Workspace (D69), calendar and contacts permissions only, a setup guide with test calls [tech §5.6]; several accounts, each attached to a space; tokens in the vault, calls through the broker [tech §5.1].
- **Provider interfaces** for calendars and contacts, with the Google REST adapter behind them (D67): the import rule and the contract tests; mail and files join in M10 and M14 [tech §5.1].
- Connections screen v1 (Google only): health (working, expiring, broken), one-tap reconnect that deletes nothing and finds the Jess calendar again, expiry warning cards [features §18b; tech §5.1, §6.1].
- `calendar_events` mirror from every account, a rolling copy (D68) with sync tokens, polling every minute or two, all-day / multi-day / out-of-office expanded to ranges, **fail closed** [tech §2.3; user-c §3.4–3.5].
- Jess calendar created per instance; writes atomic, refused if the event has changed, read back and compared, with undo; the broker refuses writes outside the Jess calendar and Jess's own events [tech §3.6, §5.1; user-c §10.3].
- Calendar conditions for the time engine: an event ended, an event changed; the count of changes each calendar's reads found as the change marker for skipping unchanged routines [tech §3.3, §3.1].
- Calendar event text written by other people marked untrusted from the start (enforced with taint in M8) [tech §1.3].
- Contacts (read only) and Places lookups (for item places), with an optional Maps key; without it, addresses are kept as typed [tech §5.1].
- Week view (read): Google colours, Jess blocks outlined and clickable; day view by default on the phone [features §19b].
- Nightly end-to-end suite started: Compose stack against recorded Google responses, Playwright on the PWA [tech §1.17].

**Onboarding and settings:** connect calendar step (Jess calendar created) [features §4b]. Settings → Connections (Google; the Maps key under Keys and logins).
**Done when:** two personal accounts and one Workspace account feed one week view; pulling the network to one calendar makes planning refuse with a reason; ending a sign-in, then signing in again, loses nothing and creates no second Jess calendar, and so does removing the account and connecting it again.

## M5 — Scheduling: windows, rules, solver, travel
**Goal:** "plan my week" produces a collision-free plan on the Jess calendar that respects the user's real rules, with undo.
**Depends on:** M4.
**Scope:**
- Windows: named weekly ranges with exceptions; inheritance space → project → mode → item; per-project caps; reachability windows on places, modes and items with no place (people in M9); the "when it can happen" line on each item [features §7; tech §3.6].
- Rule vocabulary (built-in types with parameters) and rule strength (hard, firm, soft; yours soft by default) [tech §3.6]. Custom rules come in M12.
- **Solver** (OR-Tools CP-SAT): objective order (hard → due dates at risk, then weekly objectives, then priority and urgency from slack → firm/soft → stability), rebalance before drop, drops only with your yes, firm-rule breaks as decision cards, 5-minute snap, ~5 s limit, reasons per block, unplaced items with reasons [tech §3.6; features §7].
- Solver tests: Hypothesis properties, regression weeks taken from the Hermes analysis, summer-time cases [tech §1.17].
- Many blocks per item; splittable work [tech §2.2].
- **Weekly objectives:** any item chosen for a week, in a tab of the week view or from its page, planned first by the solver, last week's unfinished ones suggested first [tech §3.5]; planning horizon setting; feasibility check further out.
- **What didn't fit:** one list on the week view with a reason and the ways out per task; an Inbox card only for one that would miss its due date [features §7].
- **Replan** button, blocks pinned when you move them, and the daily limit and breaks as rules with defaults [features §7; tech §3.6].
- Replan flow: sync all calendars, then solve, then report ("you moved 3 events; replanned around them") [tech §2.3].
- Daily conflict check that proposes moves (cards); blocks displaced by new appointments reported in one line [features §7].
- **Travel blocks:** Routes API with cache, mode rules (bike in your city, transit, taxi), buffers, written to the main calendar as busy, moving with the event [tech §3.7].
- Out-of-office events = fully off (no planning) until M17 [tech §3.11].
- Conservative capacity with a buffer (decision 9).
- **Today:** what must be decided today beside the day's plan, with its last-seen copy offline [DESIGN.md, Screens; tech §1.16].
- Week view: drag Jess blocks (through the command layer), windows as background bands, travel hatched, slack strip per day [features §19b].

**Onboarding and settings:** weekly windows step (draw and drag, all soft); first plan step (from items entered so far) [features §4b]. Settings → Schedule rules (windows editor, how full a day gets, getting around, rules of the known kinds); when a task or project can happen, on its page.
**Done when:** user C's real week (their windows, call blackout, lunch, business-hours personal tasks) plans without collisions; moving a meeting in Google and asking to replan reflows the rest; every plan change undoes.

## M6 — AI layer, budget and chat
**Goal:** Jess can talk, use its item and plan tools, and never overspend.
**Depends on:** M5.
**Scope:**
- OpenRouter through the broker; **model roles** (`chat`, `classifier`, `drafting`, `planning`, `research`, `vision`, `speech_to_text`, `embeddings`) mapped to model chains; no defaults in code; version pinning [tech §4.3].
- Harness on Pydantic AI: tool registry, grants offered and executed (network policy enforced from M11b), model and agent runs in `runs` (from M2), `run_events`, `tool_calls`, **`run_sources`** (provenance from day one), versioned prompt files, the three shapes with validation and one retry [tech §4.1–4.2, §4.5].
- **Leases and fence tokens** on every run; the command layer and `secrets` refuse writes and effects whose token is no longer current; Stop and expired leases invalidate tokens [tech §1.5, §2.1, §2.4].
- **Context assembly** per job kind with budgets [tech §4.5]: a stable part (system part, always-on context, skill index, tools), an explicit cache boundary, then the per-run part; the stable part frozen for the run; **CI test that the stable part is byte-identical across turns** [tech §1.17].
- **Always-on context, your part:** the soul file and (from M7) the working agreement loaded in the stable part, each with a size cap enforced on save [tech §2.6, §4.5; features §16b]. The core facts page joins in M9.
- Prompts written to the voice guide (D).
- **Compute budget** as currently specced (budget ideas from the code review stay parked): `cost_entries` reserve then settle, price list refreshed daily, monthly cap checked before calls (background work stops at it, typed messages are still answered, D99), warnings at 80% and the cap, allowances per space/project/routine, always-visible meter, "Model and search costs" in Activity [features §21; tech §2.5, §4.7].
- **Chat:** turns as async tasks in the API, SSE streaming with replay (`Last-Event-ID`), any number of chats, chat ↔ items links, compaction with a **structured distill before compacting** (item updates; brain facts from M9), items written during the turn, with no chat end or timed pass (D98), "show work", model switch mid-chat [features §9b; tech §1.8, §1.16, §4.5].
- Chat tools: items, labels, plans and calendar (create, update, search, plan, solve, propose moves); **ask the user** tool: in chat the run waits; in routines and background jobs the run **stores its state, parks the card and ends**, and a new run resumes from that state on the answer [tech §4.1, §1.8].
- **Help me with this** on every setup guide: a chat that knows the guide, the step and the last test (D70) [features §18c; tech §5.6].
- Pasted secrets caught before reaching the model, offered to the vault [features §18b].
- **Stop** for one chat turn or one running job (its fence token is invalidated); there is no global stop or freeze (D97) [features §9].
- Concurrency: job-queue priorities (chat → routines → background), worker cap [tech §1.8].
- OpenTelemetry export hook [tech §4.7].
- Optional soul file [features §1].

**Onboarding and settings:** models step, right after the recovery kit (D71): the OpenRouter guide and key, live list with prices, a main and a cheap model (D100), data-policy one-liner, default spending cap [features §4b]. Settings → Tools and models, holding the models and the spending.
**Done when:** the user plans their week by chat; closing the tab mid-turn and reopening shows the finished turn; hitting the cap stops background calls while typed messages are still answered and can raise it; pressing Stop during a run makes its next write fail; a routine that asks a question frees its worker until answered.

## M7 — Capture, triage, voice input and the working agreement
**Goal:** dump anything, by voice or text, and get it sorted into a plan with few questions.
**Depends on:** M6.
**Scope:**
- Screenshots in "Help me with this" [features §18c].
- Capture: + to add, with its key and typing shortcuts; text, voice, screenshot (vision role), quick capture from the phone with offline queue; sharing to Jess and icon shortcuts on Android [features §5; tech §1.16; D108, D109, D113]. Forwarded email, PDFs and long documents come in M10.
- **Speech to text:** browser recording uploaded as a file, server transcription on the `speech_to_text` role, checked in EN, FR and ES, audio deleted after, costs in Activity; mic in the Jess bar and in Add, tap or hold, recordings that wait when they can't go [tech §1.16, §6.3; features §5, §9; D107, D110].
- **Interpretation** (structured): GTD sort, what it is, mode, estimate, place, windows, confidence; clear items added at once, ambiguous ones asked, never guessed; one review per dump with all its questions; a new project only when clearly named or confirmed; duplicate check by the thing; no orphans [features §5; tech §3.8].
- **Candidates and proposals:** candidate state, per-source/kind trust for creating items, accept/edit/reject statistics, proposals to raise trust; Jess breakdowns added directly with "added 8 tasks · undo" [features §3].
- Labels: Jess labels what it adds with existing labels, and suggests a new one in the Inbox [features §4].
- Between replans, only new tasks for this week are placed in free time (D111) [features §7; tech §3.6].
- Estimates from history per mode and project [tech §3.8].
- **Working agreement:** "How to work with me" (global, optional per space), one page with two headings and a good default, with a size cap (D112); a strict rule written there is offered as a schedule rule on a card (D106); loaded in the always-on part of the context [features §6, §9, §16b; tech §2.6, §4.5].
- Every item gets do / delegate / defer / drop [features §6]. The limit on work in progress is M11's, with the weekly review. An item is Jess's only when you say so; Jess taking work by itself comes with M15, which can do it.

**Onboarding and settings:** brain dump step (voice or text; import option appears in M13) [features §4b]. Settings → How to work with me.
**Done when:** a 3-minute voice dump becomes one review; what is clear is added with estimates and windows, the answers settle the rest, what is for this week is placed and the others are planned in the next replan. Ten lines typed after + with no network arrive once each.

## M8 — Effects, approvals and trust
**Goal:** the run model, effects and approvals are enforced in code, so a tricked run is harmless.
**Depends on:** M7.

**Scope:**
- **Readers:** tool-less, network-less, typed outputs; free text tainted and stored as "claimed by source X" [tech §1.3].
- **Taint** propagation (only tightens); a tainted run reaches someone without a card only when a rule names them (D120) [tech §1.3].
- **Untrusted sources:** the full list of [tech §1.3] enforced; every tool and connector declares whether its output is trusted, **default untrusted**; untrusted text shown to a model wrapped in random-id markers with forged markers, look-alike characters and special tokens neutralised [tech §1.3].
- **Injection classifier** over untrusted content, with the prompt injection warning (Ignore it, Read it anyway) [tech §4.4; features §18].
- **Effects:** side-effect journal with idempotency keys and fence tokens, never re-run automatically; effects still running at startup become `uncertain` [tech §1.5].
- **Approval grants** minted on Approve, single-use, bound to the exact action and, for existing targets, to the target's version; **target re-check** just before executing, asking again if it changed; verified by `secrets`; standing policies [tech §1.5].
- **Declines:** `declines` table; a plain "no" blocks new cards for the same action on the same target, except in answer to a later message of yours; "no, because…" becomes a new instruction with a new card [tech §1.5, §2.4; features §9].
- **Trust ladder:** `trust_rules` with three levels (ask me, tell me after, just do it), when Jess asks (D119), ceilings for money and deletion, the "Don't ask again" tick on the approval card (D117), "why was this allowed" in Activity [features §9; tech §2.6, §1.5].
- **Your own calendar events**, the first effects: create, move, change and cancel, on calendars you own, also when the event has guests, who are then emailed. Adding and removing guests is M10's [tech §5.1; D119].
- **Model benchmark** for Jess's developers (D122): a script and a workflow started by hand, with cases for the injection classifier, the checker, sorting what you add, chat and drafting [tech §1.17].
- **Safety checker** on effects that reach someone else without a card; any doubt becomes a card (D121) [tech §1.5, §4.4].
- **Confidentiality check** on text Jess writes that reaches someone else, with the flag on the approval card: in M8, an event's title, description and place when it has guests [tech §1.5].
- Security test suite: trifecta table per run kind, broker refuses unapproved effects, text using another client's material flagged [tech §1.17].
- **Invariant tests** [tech §1.17]: a run can't create or settle an approval grant; can't raise its own budget or resume a budget-stopped run; can't change its own routine's model, schedule or grants; can't write the working agreement or trust rules; can't write after its fence token is invalidated; can't re-propose a declined action to the same target without a new message.
- Security self-check extended: no tokens in `jess` [tech §1.18].
- `jess` itself never holds tokens; every connector call goes through `secrets` (already true from M4, now tested).

**Onboarding and settings:** one-sentence trust explanation step [features §4b]. Settings → What I can do alone.
**Done when:** the security suite and the invariant tests pass; a run fed a malicious document can't make any effect; an approval for one event can't be replayed for another; an approved calendar move is refused and asked again after the event is edited in Google.

## M9 — Brain
**Goal:** one knowledge base Jess reads and writes, that the user browses and edits in the app.
**Depends on:** M8.
**Spikes first:** done on 26/12/26, GBrain kept ([gbrain-trial.md](../research/gbrain-trial.md), D137).
**Scope:**
- `brain` container running GBrain over MCP, pinned to a stable release, on its built-in database in `index/`, reading `data/` read-only and picking up each commit, its embeddings through Jess; no GBrain skills or crons [tech §6.2; D137].
- Brain interface: remember, recall, link, correct, forget; page types with fixed shape (summary, key facts, collapsed history); sources in frontmatter; outside claims kept as "claimed by source X"; correction means deletion; one owner per fact, link instead of copy [features §16].
- **Fact confidence:** every fact written carries `stated` (with the message it came from), `inferred` (tentative until confirmed or repeated) or `claimed` (with its source and the writing run's taint); a tainted run adds claims alone, and its other writes are proposals (D136); inferred facts never stated to others as fact [features §16; tech §4.1, §6.2].
- **Core facts page:** an ordinary brain page with a size cap, loaded into the stable part of every run's context; writes over the cap fail and Jess consolidates in the same step; visible and editable in the app [features §16b; tech §4.5].
- Write only if unchanged since read; changes made on the server by hand committed as "outside edit" [tech §6.2].
- App: the Brain screen, with search and its answers, page view, editing, new page, history, core facts page, confidence markers, "ask Jess to fix this" [features §16].
- Brain tools in the harness; recall in context assembly with provenance; chat distillation (before compaction) into the brain [tech §4.1, §4.5].
- **People and companies:** `people` and `organisations`, with their addresses, each confirmed or claimed, and their brain page [features §16c; tech §2.2]. Their history, last contact and keep in touch come in M10.
- **When a person can be reached:** reachability windows on people, set on their page; a task with one or several people, planned when all of them can be reached (D140) [features §7, §16c; tech §2.2, §3.6].
- Confidentiality check extended with brain links (same person or organisation), and what is sent compared with the core facts (D139) [tech §1.5].
- Security self-check extended: `brain` holds no key, reaches only `jess` and can't write the data repository [tech §1.18].

**Onboarding and settings:** the brain search model, an optional third pick in the models step and in Settings → Tools and models (D135). A Jess set up before M9 offers it on the Brain screen.
**Done when:** a page edited in the app is recalled by Jess in chat within seconds; a write of Jess's to the same page never overwrites it; a fact Jess inferred shows as tentative until confirmed; the core facts page stays under its cap.

## M10 — Email and follow-ups
**Goal:** Jess reads all mail, triages it, drafts replies in the user's voice, and chases what needs chasing.
**Depends on:** M9, and the Google account tests (see M4).
**Scope:**
- Gmail: history polling, what Jess may do chosen per account (drafts; sending; labelling and archiving), only those scopes asked for (D141), one draft kept in step with its card (D142), **send probe** at connect time (also run by the security self-check); broker blocks `messages.send` and `drafts.send` without a grant or policy [tech §5.1, §1.5, §1.18].
- Gmail history ids as change markers for skipping unchanged routines [tech §3.1].
- Mail readers: triage that learns from your corrections, with its daily card and its list in Automations (D144), suggested actions, candidates from mail (never slotted until confirmed), injection signals [features §14; tech §1.3].
- **Confidentiality check on mail**, tested on invented threads and judged on real mail at acceptance (D150) [tech §1.5].
- **How you write** (D145): the page with its parts, the interview, lines offered from your corrections.
- Drafted replies in the user's own voice (not Jess's voice guide) and the sender's language; sending account follows the item's space; sending through trust ladder and confidentiality check [features §14; tech §1.5].
- Labels for delegation: "Jess: manage", "Jess: follow", and "Jess" (thread → task) [tech §5.1].
- **Follow-ups:** mail conditions (reply arrived on a thread, with deadline), `waiting_on` nudges, chase drafts [features §13; tech §3.3].
- **Prepared messages:** what Jess can't send itself, such as a WhatsApp message, is a card with the text and a link that opens it ready to send [features §13]. The send list that gathers them comes in M11, with the wrap.
- Meeting times proposed; notes before a meeting, in the Week only; inviting guests to events through the trust ladder [features §14; tech §5.1].
- Completion detected from signals (email sent, event finished) [features §12].
- **Sources and ingestion** [tech §2.9; features §5b]: `sources`, `source_segments`, `source_links`; the `sources/` store, added to backups and restore; storage mode per connection (Gmail and Drive linked, attachments included); pipeline (segment, classify, route against existing items through a code-built shortlist; new candidates for what was said, never the source itself); one review card per source; `read_source` and `search_sources` tools that taint; segment-level provenance; ingestion on demand, by the "Jess" label, or offered on a thread about several things; as routines the user asks for in M12.
- Upload of any file, stored as a snapshot source; the kinds of D149 are read, each in a limited process of its own [features §5, §5b].
- **A meeting agreed in a thread with no event** becomes a suggested action, with the event and its invitation prepared [features §14].
- **Recipient check on mail and guests** against people's confirmed addresses, and for unknown ones from the address and domain, with the approval card's large warning, as in the mockups [features §18; tech §1.5; D133].
- **People from mail:** everyone you wrote to, as far back as you choose, a page only once there is something to say (D146).
- **People's history:** `contacts_made`, on the people and companies of M9; last contact from mail and meetings; keep in touch as a follow-up [features §16c; tech §2.2].

**Onboarding and settings:** mail in the same step and sign-in as calendars (what Jess may do, send probe result, how far back to look for people); an account connected before gets one Inbox card (D147). Settings → How you write. Settings → Connections (Gmail scope and probe).
**Done when:** a week of real mail is triaged with drafts in the right language; a draft that quotes another client's notes is flagged on its card; a "Jess: follow" thread is chased on time; an email thread touching three projects becomes one review card that updates the existing items, and "what did they say about X?" finds the passage.

## M11 — Notifications, inbox and routines
**Goal:** Jess reaches the user only when it should, and runs their briefings and reviews the way they want them.
**Depends on:** M10.
**Scope:**
- **Web Push** (VAPID, the key and the sending in `secrets`), `push_subscriptions`, encrypted for each device, in-app display instead of push on the focused device [tech §3.12].
- Notification gate in code: the five allowed kinds as an enum, each on or off, quiet hours from the windows and current zone (D162), a daily limit only if set (D157), decision deadlines pushed only when the next check-in is too late, grouping, already-raised check, time-off hook (filled in M17) [tech §3.12; features §22].
- **Never raise the same issue twice:** on the card, as since M1 (D161); failures follow the one-alert-per-incident rule from M2 [tech §2.4, §3.12; features §9].
- `notifications` table, "why did you ping me?", "less of this", at once (D154) [tech §3.12].
- **Decide-by times** on every decision; check-in placement [features §9b].
- Failures of things you depend on notify (backups, calendar reads, connections, the security self-check) [features §22; tech §1.18].
- **Routines made of parts** (D156): the morning brief, the evening wrap and the weekly review, parts of your own, routines of your own, a page from your template; times that follow your hours [features §10; tech §3.13].
- The weekly review as a page, and a card that stays in the Inbox until done or skipped; last week's objectives scored, projects with no next step, the new week's objectives, plan my week [features §3, §10].
- **A task that slipped** moves by itself (D153), and put off three times gets a question (D159); "I did it" and "took longer / about right / quicker" in the wrap [features §12].
- **Send list** in the wrap, or at a time you choose [features §13].
- **Slow burn, your part** (D158): per space, one a week, at most two active; its settings [features §11].
- The monthly look at models (D160, script only) [tech §4.3].
- **Next step** beside progress on projects, objectives and tasks with steps [features §3; tech §2.2].
- **Reading aloud:** the `text_to_speech` role, on replies, the brief, the wrap and the review [features §22; tech §6.5].

**Onboarding and settings:** default routines step (morning brief, evening wrap, weekly review on one card) [features §4b]; push permission on each device; the voice as an optional pick in the models step. Settings → Notifications. A routine's page in Automations.
**Done when:** a week of use produces only pushes of an allowed kind, each with a reason, none in quiet hours but reminders and check-ins; the weekly review runs from prep to a solved week with a part of your own in it; an issue dismissed on Monday doesn't come back on Tuesday unless its deadline moved.

## M11b — Sandbox and egress
**Goal:** a place to run code where a tricked or broken script can harm nothing and take no key with it.
**Depends on:** M11. Moved out of M8 because its first user is M12 (D116).
**Spikes first:** done on 27/12/26 ([sandbox-spikes.md](../research/sandbox-spikes.md), D169).

**Scope:**
- `sandbox` container, **hardened**: read-only root, all capabilities dropped, `no-new-privileges`, a seccomp and an AppArmor profile of our own (never `unconfined`), pids/memory/CPU limits, bounded tmpfs, and a **validate step that refuses weaker settings**; baked dependencies (Playwright, git, Python); per-run `pip install` when allowed; nightly restart [tech §1.6].
- **Per-run isolation** with bubblewrap: own process, mount and network namespaces, read-only base, per-run tmpfs folders, resource limits, own user namespace; **empty allowlisted environment** per run [tech §1.6].
- `egress`, iron-proxy, with per-run policies `none` / `named` / `external`, per-run credentials, SSRF guard (private, loopback, link-local and metadata addresses refused; proxy and CA settings locked) [tech §1.4].
- **Placeholders for sandbox credentials:** scripts get sealed placeholders; `egress` swaps in the real secret (resolved through `secrets`) only for that secret's allowed hosts, fails closed otherwise, stops at run end; every swap logged as a secret use [tech §1.4, §6.1].
- Workspaces: per-task folders owned by `jess`, streamed in and out, quotas, idle cleanup [tech §1.7].
- Sandbox tool family for agent runs (Python/bash, files, git, downloads) [tech §4.1].
- Security tests: egress policies hold, placeholders only reach allowed hosts, the sandbox validate step refuses weaker settings [tech §1.17].
- Security self-check extended: egress policy per run kind, sandbox hardening and isolation settings, no tokens in `sandbox` [tech §1.18].

**Onboarding and settings:** none new.
**Done when:** a script run in the sandbox can call its API through a placeholder but can't send the key to another host; a run with policy `none` reaches no network; a sandbox with weaker settings refuses to start.

## M12 — Script library, skills and self-learning
**Goal:** Jess turns repeatable work into tested scripts in one well-built codebase, keeps prose skills for judgment, and keeps both healthy.
**Depends on:** M11b.
**Scope:**
- **Scripts first** [features §2, §17; tech §4.6]: whatever is deterministic is code; what you ask for twice, Jess offers to keep, as a script, a script with a skill, or a skill last (D170); prose skills (SKILL.md) only for judgment or language.
- **The script library:** one Python package in `data/skills/` with shared modules and reuse; uv, ruff, a type checker, pytest, a lockfile; any published package, guarded by code (D163); runs in the sandbox. Never Jess's own internal code, which is maintained through fact and never modified by Jess [tech §4.6]. Its first task settles the layout.
- **What a script reaches:** Jess's own tools, under the run's grants (D166); services you allowed, once each, the only card a script needs (D167).
- Skill and script index in context, load on demand; tools list / read / run / write [tech §4.6].
- **When new work is used for real:** scripts only after tests, lint and type checks pass in the sandbox; prose skills at once, as untrusted guidance; skills used by routines or leading to effects need a recorded example checked first [tech §4.6].
- **A script that crashes is repaired and run again** (D171); a skill that fails twice in a row gets a drafted fix [tech §4.6].
- **Looking back on work** when there is something to learn (D164), with the review rules; **from a tainted run, only a draft** [tech §4.6, §1.3].
- **Drafts** beside the version in use, in the Brain [tech §4.6].
- **Weekly curators,** each a run of its own: scripts, skills [tech §4.6], and, as its own routine, the brain (D172) [tech §6.2].
- Lint limits: short descriptions, capped bodies, stacks of "never"/"IMPORTANT" flagged as rules that belong in code [tech §4.6].
- Outside skills land in quarantine; installing one is a conversation [features §17]. Shipped skills can be changed, and an update is put together with yours (D173).
- Git history: "revert what you changed" by asking [features §17].
- Skills and scripts browser and editor in the app; limited to a space when needed [features §17].
- **One word, routine** (D165): the rename, scripts and skills as parts, and starting when something happens. Going through mail and documents is one you ask for [features §5b, §10].
- **Any kind of file** read with code Jess writes (D149) [features §5b].
- **Custom scheduling rules:** plain-language rule → small tested Python function in the script library, run in the sandbox, returning ranges for the solver [tech §3.6].
- **Theme skill shipped:** Jess writes or changes the theme's draft when asked; the user previews and keeps it [features §23; tech §4.6].

**Onboarding and settings:** Settings → Skills and scripts (what waits for you, how often the curators run, the services scripts may use, what is parked).
**Done when:** a task asked for twice in a chat becomes, on accepting the offer, a tested script in the shared library that reuses an existing module; a script broken on purpose is repaired and runs again; "no calls on Friday afternoons" becomes a tested custom rule the solver respects; a reflection on a run that read an email produces a draft, not a live change; the code curator merges two near-duplicate helpers with tests passing.

## M13 — Import from other assistants and tools
**Goal:** you bring what you have elsewhere, in parts, whenever you like.
**Depends on:** M12.
**Scope:**
- **Long work from a chat** handed to a background job linked to it, which reports back there; an import is its first use [features §9b; tech §1.8].
- **Import as a shipped skill** (D177), from a dump: a zip or files in any structure, and a prompt that makes another assistant export everything. No code for one assistant or app, no screen of its own [features §4b; tech §4.8].
- The dump in its own folder, secrets taken out, deleted 30 days after the last answer [tech §4.8].
- **In parts:** pieces listed by code, grouped by a run, then a run and an Inbox card for each part, 3 waiting at most; the state in the database [tech §4.8].
- Tasks, notes tidied and whole (D178), rules, scheduled jobs, scripts and skills re-evaluated and never copied [features §4b; tech §4.8].
- Importing again: only what is new or changed. The cleanup task [features §4b].

**Onboarding and settings:** offered beside the brain dump [features §4b]. No Settings page.
**Done when:** a real Hermes export (user C's), a Notion export and an Obsidian vault are brought in part by part, over more than one day; importing one again proposes only what changed; nothing imported runs before passing its tests.

## M14 — The web, and any app you use
**Goal:** Jess can research the web, use any of the user's apps, and work with their other agents.
**Depends on:** M13.
**Scope:**
- **Research:** Jess's own search without a key, or by a connection or the model provider if chosen; researcher sub-runs with a question written by core and a typed report; pages read in the sandbox, only at addresses the run was given [features §18b; tech §5.4, §1.3].
- **Sub-runs:** delegation tools, with the fixed denylist (no further sub-runs, no messaging you or posting, no sign-in, no paying, no routines or schedules) on top of grants [tech §1.4].
- **Research before a task's slot** [user-c §3.7; features §11; tech §5.4].
- **Watching the web and connected apps:** "tell me when", by a script with a saved state [features §22; tech §3.3].
- **Home route:** first its spike; then `home-exit`, the second proxy, the route of pages, its setup guide, health row and self-check. The browser uses it in M19 [tech §5.5, §5.4, §1.18].
- **MCP on the web:** the client through the broker, the ways of signing in, tool picker with safe defaults, descriptions pinned with a CI test that a changed one is withheld, trust level per connection [tech §5.2, §1.17].
- **Connecting by asking:** the skill that finds how a service connects, the card with what was found and its warnings, a pasted configuration; connections proposed when a task needs one [features §18b; tech §5.2].
- **Local MCP servers** in the sandbox [tech §5.2].
- **Any API** as a connection, from its description and a key [features §18b; tech §5.8].
- **Drive** as you choose, never copied; the folder limit in `secrets` [features §18b; tech §5.1].
- **After every meeting:** the notes gone through from whichever connection has them, copied or linked as chosen on its card [tech §2.9, §5.2].
- **Import from a connection:** any connected app read as a dump, for the import skill of M13, and its cleanup task done by Jess with your yes [features §4b; tech §4.8].
- **Keys for your other agents:** the MCP server and the API routes open to them, "working on it", talking to Jess, the test that lists what a key can reach [features §18b; tech §1.20].

**Onboarding and settings:** an onboarding step that suggests the home route, optional; search works without anything. Settings → Connections (add by name, address or configuration; keys of other agents). **Settings → Tools, first version:** what searches, the route of pages and its guide, health, monthly cost (speech to text shown with a link to its model role) [features §18b].
**Done when:** Jess connects two services it has no code for, one on the web and one local, with reads on and actions set to ask; a research task returns a sourced report without the researcher ever seeing private data, and an address a page made up isn't opened; with the home route on, a site sees the home IP, and with the computer off the page is still read; the notes of a meeting are split into topics and routed to existing projects after it; another agent adds a task, asks Jess a question and can't send an email through it.

## M15 — Jess's own work: delegation, working together, slow burn
**Goal:** Jess finds what it can do for you, learns what it may take, and works on it by itself, like a human assistant.
**Depends on:** M14.
**Scope:**
- **Jess works on its own tasks:** background agent runs per task with isolated context and typed outcomes (done / progress / needs you / waiting on someone / failed), parent-owned writes; approvals and questions parked as cards without holding a worker (from M6) [user-c §11; features §9; tech §4.1, §1.8].
- It asks only what it can't settle itself, says when it can't do the work and gives it back, and does it again when you correct it [features §9].
- Jess never marks your tasks done without telling you; anything it closes is listed for a check [features §9].
- **Taking work:** Jess offers work on your tasks and on what comes in, names the kinds itself, learns from your answers, and offers once to stop asking; prepared up to the first effect that needs you [features §9; tech §2.6; D124, D195].
- **Slow burn, Jess's part:** it prepares what it may on what you never get to, so that your slot holds only human steps (the slots come in M11) [features §11; D196].
- **"Talk about it" on every Inbox card,** with the next card following, and no model called until you write [features §9a; D194].
- **Jess uses its own fixes at once:** changes to skills and scripts, said in Activity with Undo; only those from outside words, or that can't be put together with yours, are an Inbox card [features §17; tech §4.6; D198].
- **Tasks you do together:** prepared before their time, a notification when it comes, and a chat on the task; no polling [features §8, §9a, §22].

**Onboarding and settings:** Settings → What I can do alone lists the kinds of work Jess learned; Settings → Notifications has "A task we do together starts".
**Done when:** a delegated research-and-draft task is worked on by Jess overnight and ends as one Inbox card, which can be talked about; after five yeses to one kind of work Jess offers to stop asking, and then takes the next one by itself; a task done together opens at its time with Jess's part ready.

## M16 — Capacity, coaching, goals and progress
**Goal:** plans match what the user actually gets done, and goals show real progress.
**Depends on:** M15.
**Scope:**
- **Capacity statistics:** nightly script comparing planned vs done per weekday, mode and window; outside-event slips separated from overcommitment; trip and time-off days excluded [tech §3.9].
- Estimate learning from signals (blocks moved, split, extended, edited in Google; time to done; wrap feedback), ratio per mode and project, bigger buffer for more uncertainty [tech §3.8].
- Solver uses realistic capacity plus buffer, under the daily limit, from the first answers (D201, D202), with overtime for urgent work alone (D205) [features §7, §9c].
- Coaching as a part of the weekly review, yours to move, change or turn off, with its skill, which ships here, and the numbers it rests on (factual, dated evidence, never shaming) [features §9c; D203].
- **Goals and objectives:** measures with targets and readings (script where possible, derived from tasks, or asked in review), a number for every goal, at risk, serves-links, review rhythm, time boxes, key results as child items [features §3; D204].
- **Progress:** finite projects against their backlog with a growth indicator; ongoing projects as throughput; goals by measures [features §3].
- Goals review every three months, for yearly goals and the quarter's objectives, booked by itself [features §10; D208].

**Onboarding and settings:** the goals review beside the other routines; what you usually get done beside the daily limit in Schedule rules.
**Done when:** on recorded weeks, the plan's daily load comes closer to what gets done from the first week on, and nears it within the buffer; an urgent task makes a day of overtime that says why; an objective with two measured key results shows progress and appears in the goals review.

## M17 — Trips and time off
**Goal:** Jess plans correctly when the user travels or is off, by their own rules.
**Depends on:** M16.
**Scope:**
- **Trips:** detection from flights and hotel events or a device zone change, one-card confirmation, current zone resolution, follows-me windows and routines, reduced capacity on travel days, home-tied items held, travel modes switched to trip defaults, base address for travel blocks, trip as a project [tech §3.10; features §7b].
- **Time off:** by space, from the calendar (out-of-office events, an ordinary event where Google has none); description → typed rules (blocked time, allowed windows with limits, exception kinds, routines paused, notifications), confirmation card with a typical-day preview, fully off by default, last time's rules offered [tech §3.11; D206].
- **Public holidays** as days off work, those you respect [features §7b; D209].
- **Gmail's automatic reply,** on a card [tech §3.11; D207].
- Integration: solver (exceptions as approval cards), notification gate, routines paused without missed cards, decisions held, invitations never accepted, personal tasks in work hours when off work only [tech §3.11, §3.4, §3.12].
- **Return briefing** [features §10].
- Week view: trips and time off as bands across days [features §19b].

**Onboarding and settings:** the permission for automatic replies, in the Google sign-in; public holidays in Schedule rules.
**Done when:** a described ski week produces the right typical-day preview and holds; a Lisbon trip shifts the morning brief to 07:00 local without moving meetings.

## M18 — Views and files
**Goal:** the few versatile views from the spec, complete.
**Depends on:** M17.
**Scope:**
- **Graph on a timeline:** dependencies laid out over time (Gantt-like), unscheduled items in a side lane [features §19b].
- List view complete: filters by space, project, life area, owner, status, window, goal; saved filters; filters created by asking Jess [features §19b].
- Week view complete against the spec (anything not yet covered) [features §19b].
- Item page complete: body, update log, comments, children and progress, "when it can happen", files [features §3, §19b].
- **Files area** per project (`data/files/`), documents Jess writes and maintains, readable and commentable; pointers to outside sources (shared Drive folders) [features §15].
- Phone pass over every screen [features §19b].
- **Office files:** the libraries and LibreOffice in the sandbox image, the make, look and fix loop, the shipped skill, versions and what changed; look and past work from the brain, Drive or git [features §15; tech §4.9].

**Onboarding and settings:** none new.
**Done when:** every screen works on the phone; a project's timeline shows its dependency chain against the week plan.

## M19 — Browser actions and purchases
**Goal:** Jess can complete website actions and purchases end to end, within approved mandates.
**Depends on:** M18, **and the payments spec**: payments are not fully specced yet [features §19]; they are specced before this milestone, starting from the research notes in [payments-notes.md](../spec/backlog/payments-notes.md). The purchase scope below is re-checked against that spec before issues are created.
**Spikes first:** Playwright through the home route built in M14 [tech §5.5, Backlog].
**Scope:**
- **Browser provider interface:** local Playwright in the sandbox (default), cloud browser; provider CAPTCHA solving off [tech §5.5].
- **Network routes for the local browser:** direct (default) and the home route of M14: one route per session, per-site rules, offline behaviour (wait / direct / cloud) [tech §5.5].
- Website logins filled by `secrets`, matched to the exact page origin, never seen by the model (page returned with values masked); import of logins from Bitwarden [features §18; tech §6.1, §5.5].
- **Handoff to you:** pause, "Needs you" notification, live view of the paused session streamed over the tailnet (or the provider's live-view link), Done to continue; fallback with prepared steps [tech §5.5].
- LLM doer for website actions: approved arguments only, one tool, in the sandbox [tech §1.3].
- **Wallet connector** with one flow: purchase mandate → code-built approval card → payment within the mandate [features §19], as detailed by the payments spec.
- Providers in scope: (1) manual (Jess prepares the cart, you pay); (2) Jess buys with a card stored in the vault after approval, the doer typing it into checkout, local browser preferred [tech §6.4]. Configurable per working agreement.
- **Purchase budgets:** attachable to anything with a period, strictest wins, spend tracked from receipts, purchases as exact records [features §21; tech §2.5].

**Onboarding and settings:** Settings → Purchases (mode, budgets, stored card in a secure field), Settings → Tools extended with the browser (provider, route, per-site rules, offline behaviour).
**Done when:** a purchase within its mandate completes end to end after one approval; a CAPTCHA mid-flow hands over to the user and resumes; a site rule sends a login through the home route and the site sees the home IP; with the home computer off, the run parks and resumes when it's back; a run on the home route can't reach a home-LAN or tailnet address; plus the payment spec's own exit criteria.

## M20 — Slack, WhatsApp, LinkedIn and live voice
**Goal:** Jess is where the user's messages are, and can be talked with.
**Depends on:** M19.
**Spikes first:** messages spike and live conversation spike [tech, Backlog].
**Scope:**
- One Slack app per workspace from a provided manifest, tokens in the vault, Socket Mode, each workspace bound to a space; admin-approval case explained [tech §5.3].
- DMs and threads map to chats; messages from other people are untrusted content; decision cards as Block Kit from the same schemas (Slack variants of the D components); Jess only posts where you asked [features §22; tech §1.16, §1.3, §5.3].
- Slack DM as an optional extra notification channel per kind [tech §3.12].
- Linked once by your Slack user ID [tech §1.9].
- **WhatsApp and LinkedIn:** the messages interface, the `whatsapp-bridge` container and the Unipile adapter; reading, drafts as cards with Send, exchanges added to people's history; the self-check covers who can reach the bridge [features §22, §16c; tech §5.7].
- **Live conversation** [features §22; tech §6.5].

**Onboarding and settings:** connect Slack (optional step). Settings → Connections (Slack, WhatsApp, LinkedIn).
**Done when:** a decision card answered in Slack commits the same as in the app; two workspaces map to their spaces; a WhatsApp reply goes out from its card and can't go out without it; a spoken conversation adds a task and stops at an approval.

## M21 — Claude subscription bridge
**Goal:** the user's Claude subscription can serve model roles.
**Depends on:** M20.
**Spikes first:** Claude adapter spike: drafting role through `claude-bridge`, latency and reliability [tech §4.3].
**Scope:**
- `claude-bridge` container holding only the CLI and the login, reaching only its provider; `claude -p` as a Pydantic AI model with Claude Code's own tools off; every tool call through Jess's harness [tech §4.3].
- Per-role choice of the bridge; calls recorded at zero cost but counted; fallback to OpenRouter with no code change [tech §4.3, §4.7].

**Onboarding and settings:** models step offers the bridge when configured. Settings → Models.
**Done when:** the drafting role runs through the bridge, and the model benchmark's drafting cases pass on it; stopping the bridge falls back to OpenRouter.

---

## Stretch (after M21; not built in this plan)
- Codex bridge (same pattern as M21) [tech §4.3].
- Discord channel [features §22].
- Payment providers beyond a stored card: virtual-card issuers and card-network agent programs, after the payment spike for an individual in Spain [tech §6.4].

- Self-hosted Whisper for speech to text [tech §6.3].
- Family members as separate users (multi-user) [features §4].
- Microsoft 365 and other core connectors behind the same interface [features §18b].
- Richer generative UI beyond the card templates [features §9b].
- Dedicated dashboards per life area [features §19b].
- An own email address for Jess [features §22].
- Off-site backup cleanup beyond the size-watch card [tech §2.8].
- Compute-budget extras (cost estimates on routine creation, per-task spend check-ins, anomaly breaker, per-run ceilings): **pending the budget discussion** ([budget-notes.md](../spec/backlog/budget-notes.md)), which may move some of them into M6 [features §21].
- Real inbound webhooks through Tailscale Funnel [tech §1.9].
- A full CRM: pipelines, deals, teams ([crm-notes.md](../spec/backlog/crm-notes.md)) [features §16c].
