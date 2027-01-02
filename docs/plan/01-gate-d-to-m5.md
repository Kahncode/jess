# Jess — Implementation plan: gate D to M5

Part of the [plan](00-implementation-plan.md), which has how to use it, the decisions settled in it ("decision 3"
here is one of those) and the definition of done.

## D — Design gate: voice, design system, mockups (human work)
**Signed off by the owner on 17/12/26:** [voice guide](../brand/voice.md) with its
[wording](../brand/voice-patterns.md), [design system](../design/DESIGN.md) and mockups (`web/design/mockups.html`).
**Goal:** every screen and every sentence Jess shows comes out right the first time, because the look, the components
and the voice are settled before code.
**Depends on:** the specs.
**Who:** the project owner, with Claude helping draft. Not issues for the factory; the factory consumes the outputs.
**Scope:**
- **Voice guide** (Jess speaking as itself; distinct from drafts written in the user's voice):
  - Principles: terse, lead with the answer, numbers first, no personality or role-play by default, never shaming, "asks
    little" [features §1–2; [decisions.md](../spec/decisions.md) §Visual direction].
  - Patterns with examples for: replies and "stopped because…" (including "stopped because you declined…"), decision
    cards (each template), approval cards (including the confidentiality flag and "this changed since you approved,
    approve again?"), notifications (each of the five kinds), briefings and wraps, onboarding steps, empty states
    ("nothing needs you"), errors and failures (one alert per incident), undo lines, Activity entries,
    missed-while-offline cards.
  - Locale: English UI; dates, times, amounts and the first day of the week in the browser's locale (D49); how
    plain-language rules and windows are phrased back.
  - Word list: the user-facing terms from the glossary [tech, Glossary] and which internal terms never appear in the UI.
- **Design system:**
  - Tokens, type, spacing and motion: settled in [DESIGN.md](../design/DESIGN.md) (D37, D43 to D45).
  - Components: decision card templates (choose, approve, confirm, fill in), approval card, item row, item page parts,
    chat message with "show work", capture review card, inbox card, budget meter, space switcher, Jess bar with mic,
    week-view blocks (Google colours, outlined Jess blocks, hatched travel, window bands, trip and time-off bands, slack
    strip), timeline-graph nodes and edges, connection health row, secure secret field, notification, fact confidence
    marker (stated / inferred / claimed).
  - Logo (the android, on the right of the header, D37), wordmark (lowercase "jess") and app icon, with a version that
    reads at 16 px.
  - Desktop and phone rules (day view on the phone, what collapses).
  - Recorded so the front end can implement it as tokens and a component library in M0–M1.
- **Mockups** of the core screens, desktop and phone: onboarding wizard (main steps), Today and Inbox, chat, item page,
  list view, week view, timeline graph, capture review, approval with confidentiality flag, Activity with "why",
  Connections and secrets, Settings (schedule rules editor, trust, tools), time-off confirmation with the typical-day
  preview, brain page and search, core facts page, notification.

**Done when:** the voice guide, design system and mockups are signed off by the owner, and stored with the project
(docs, or Claude artifacts linked from a project doc), so that every UI issue can point at them.
**Can run in parallel with D:** everything in M0 that has no UI, and the Google account tests of M4.

## M0 — Bootstrap and platform
**Goal:** a repo that builds, tests and ships an empty Jess to a VPS that updates itself safely.
**Depends on:** D, for its front-end baseline only.
**Scope:**
- Bootstrap tasks 1–3 [tech, Bootstrap]: diff fact's FastAPI backend against the owner's FastAPI template and backport;
  create the `jess` repo from it; onboard it into fact with the CI pipeline adapted from [tech §1.17] to what fact
  provides.
- Backend conventions section written after the template update [tech, Backlog].
- Stack baseline [tech §1.11]: FastAPI, SQLAlchemy 2 + Alembic, Pydantic v2, procrastinate, uv, ruff, pytest; API and
  worker as two processes of one image; health endpoints.
- Front-end baseline: React + Vite PWA, installable, with the tools of D51; **design-system tokens and component library
  implemented from D**, with a component gallery page used in reviews. Built so a theme can override it: cascade layers,
  role-named tokens for every value (including durations used in JavaScript), readable class names, state in attributes
  [DESIGN.md, Themes; tech §1.19].
- Compose file with `jess` and `postgres`, the network layout for all future containers, per-container CPU and memory
  limits [tech §1.2, §1.8].
- Host install script (Python) [tech §1.11, Bootstrap 4]: Tailscale, Docker Compose, the `jess` host user and group,
  `/srv/jess/` layout with setgid and umask rules, UID/GID into `config/.env`; a review of the server with optional
  fixes [tech §1.9, §1.13–1.14].
- File ownership: images run under any UID; CI test that files written from each container come out owned by `jess` and
  group-readable; the updater's ownership check and repair [tech §1.14].
- Release to GHCR and the **host updater** on a systemd timer: drain, snapshot (everything an update can change), pull,
  signature check, health check, rollback; auto mode (ask mode lands in M1 when the app exists) [tech §1.10].
- Migrations policy: up and down on a real PostgreSQL in CI; expand/contract is checked from 1.0 (D42) [tech §1.10,
  §1.17].
- **Security self-check, first version** (`jess doctor --security`): run by the updater at every start and after every
  update, and in CI against the Compose file; checks shared-folder permissions and that the tailnet is the only
  listener. Later milestones add their checks [tech §1.18].

**Onboarding and settings:** none yet (no app).
**Done when:** a fresh VPS runs the install script, starts Jess, and a new release is picked up overnight; a
deliberately broken image is rolled back automatically; the component gallery matches the design system; the security
self-check flags a deliberately opened public port.

## M1 — Core data, app shell, decision cards and onboarding frame
**Goal:** the user can sign in, set up spaces through the wizard, and manage items by hand with undo and Activity.
**Depends on:** M0.
**Mockups first** (decision 1), drawn with the owner and signed off before any UI issue: signing in again; Settings
pages for you, spaces, devices, theme, and updates with their approval card. Work with no UI doesn't wait. **Signed off
by the owner on 20/12/26**, with the item page's More menu and labels (`web/design/mockups.html`).
**Scope:**
- Access: tailnet only, passkeys (WebAuthn) with `jess setup-code` on the host (short-lived, single use, locked after a
  few wrong tries; also the way back in, D54), printed by the installer; httpOnly sessions, the list of devices and
  passkeys, CSRF header [tech §1.9].
- Data: `users` with row-level security, `spaces`, `items` with every facet as a typed column, `item_links`,
  `labels`/`item_labels`, `waiting_on`, `measures`/`measure_readings` (tables only), `blocks` (table only),
  `item_events`, `body_revisions`, `settings` [tech §2.1–2.2, §2.6].
- Command layer with change sets, undo and the Activity timeline (basic) [tech §2.1, §2.7; features §9]. The fence-token
  check is added in M6, when runs exist.
- API: REST with idempotency keys on every write; one SSE events stream per open app; OpenAPI → generated TypeScript
  client with TanStack Query [tech §1.16].
- Presets as UI over facets (task, project, goal, objective; routine and follow-up come with the time engine in M2);
  state vs status; origin immutable [features §3; tech §2.2].
- App shell, with each navigation entry added by the milestone that builds its screen (no Jess bar before chat in M6):
  list view (basic filters), item page (body, labels, update log, comments), Activity, Settings, space switcher; desktop
  first, usable on the phone [features §19b].
- **Decision cards:** typed templates (choose, approve, confirm, fill in) rendered by fixed React components; expiry
  defaulting to no; one-tap answers with undo, queued in IndexedDB while offline; answers applied by code where possible
  [features §9b; tech §1.16, §2.4 `decisions`].
- Inbox (cards waiting for you), shown in-app only.
- **Shortcuts and formats:** keyboard shortcuts on every list and card, and the one formatter for dates, times and
  amounts [features §19b; tech §1.16].
- **Themes:** the user's CSS and assets in `data/theme/`, served after Jess's own styles; upload, preview with a
  15-second return, keep, on and off, `?theme=off` [features §23; tech §1.19].
- Offline: app shell and last-seen Inbox read-only (Today in M5); queued decision answers [tech §1.16] (capture queue in
  M7).
- Updater **ask mode**: approval card in the app [tech §1.10].

**Onboarding and settings:** the wizard framework (card-based steps, skippable, resumable, re-enterable from Settings;
steps and features added by a later release arrive as one Inbox card); steps: sign in with passkey, "you" core (name,
home place, home time zone), what to help with (work and/or personal, life areas as labels) [features §4b]. Settings:
spaces, labels, devices and passkeys, update mode, theme, keys and formats.
**Done when:** a user completes the first wizard steps on a fresh instance, creates projects and tasks in both spaces,
undoes a bulk change, and answers several cards offline that apply when back online; a theme that hides the whole page
goes away by itself after a preview, and with `?theme=off` once kept.

## M2 — Time engine
**Goal:** anything can have a next wake time, and routines run exactly once, on time or knowingly late.
**Depends on:** M1.
**Mockups first** (decision 1), drawn with the owner and signed off before any UI issue: on the item page, Repeat (both
kinds, and what a missed one does), Remind me (at a time, or when another task is done), a repeating task with its past
and next occurrences, moving or skipping one occurrence; in the Inbox, a reminder, a late reminder, the missed card and
a failure alert; in Automations, a reminder, a routine not tried yet, moving one occurrence, pausing until a date and a
paused space. Work with no UI doesn't wait. **Signed off by the owner on 20/12/26** (`web/design/mockups.html`).
**Scope:**
- `wakes` table; worker loop with `FOR UPDATE SKIP LOCKED`, sleeping to the next wake (≤60 s) and woken by
  `LISTEN/NOTIFY`; each wake claimed once, with its run recorded and its job queued in one transaction; none claimed
  during the update pause; a run interrupted by an update or a crash runs again under the late-wake rules [tech §3.1].
- `runs`, holding script runs from now on (M6 adds model and agent runs to the same table) [tech §2.4].
- Typed results (`deliver`, `silent`, `progress`, `failed`, `needs_you`); a routine exists only once registered and
  test-fired; output kept per run [tech §3.1; features §8].
- **Failure policy** [tech §3.1]: preflight before a run (routine marked blocked with one alert); transient failures
  retried with backoff (30 s → 1 min → 5 min → 15 min → 60 min), then the next scheduled time; failures grouped by a
  normalised error signature into **one alert per incident**, raised on the second failure in a row, reminded once a
  day, silent once acknowledged; `needs_you` and blocked results stay flagged across later quiet runs until progress or
  success. Alerts are Inbox cards (push in M11).
- **Gentle restart:** agent wakes start about 2 minutes after the worker is up; only a few catch-ups run at once [tech
  §3.1].
- Recurring series [tech §3.2, §3.10; features §3]: **on a schedule** (RRULE with local time and **time-zone mode**,
  follows me / fixed) or **after it was last done** (D55); month ends and summer time as tech §3.2 says; `occurrences`
  with per-occurrence exceptions (skip, move, change), generated a few weeks ahead; flexible windows (earliest, ideal,
  latest); for your own tasks, **still needed** or **skip if missed** per series (D56).
- Conditions framework: registered code checks with polling interval, optional deadline and **a small saved state per
  condition** (returning `{fire, state}`), so changes are detected in code; first checks: item status changed, a time
  passed [tech §3.3] (mail and calendar checks arrive with their connectors).
- **Skip when nothing changed:** the framework for skipping a routine whose sources' change markers are all unchanged
  and whose last run succeeded; markers are added by each connector (Calendar in M4, Gmail in M10) [tech §3.1].
- Late wakes: late limit per kind, run-once-late, grouped "missed while I was offline" card expiring to skip [tech
  §3.4].
- **Reminders** on any item, at a time or on a condition with a deadline, as Inbox cards with Done, In an hour and
  Tomorrow (push in M11); always delivered, however late (D57) [features §3].
- Stop, first part: pause a routine (skip next, pause until…, pause a whole space), with reminders you set still
  arriving [features §9]. Stop for a chat turn or a running job comes with M6.
- Script-only routines as the first rung of the ladder [features §2]. No routine of Jess's own ships in M2: the first
  are backups and the restore test (M3); M2's tests register their own.
- The routine and follow-up presets in the UI [features §3]: your repeating tasks stay in Projects; routines, follow-ups
  and reminders are in Automations.

**Onboarding and settings:** the Automations screen (list, pause, skip next, test-fire), without costs, "Change it" and
Stop, which come with their milestones [features §9]. Repeat and Remind me on the item page.
**Done when:** a weekly routine with a moved single occurrence fires correctly across a summer-time change; a routine
due during a 3-hour outage runs late or produces one missed card, never twice, and a reminder due during it arrives
once, late; a routine failing 10 times in a row produces one alert, not ten; a task due every 2 years and done 3 months
late keeps its next date, and one due 12 months after it was done moves by those 3 months.

## M3 — Vault, recovery kit, backups and heartbeat
**Goal:** secrets are safe and the instance survives losing the VPS.
**Depends on:** M2.
**Scope:**
- `secrets` container: encrypted store in `vault/`, master key as root-only file mounted read-only, service credential
  for `jess`; the reason it is a separate container written into the code's docs [tech §6.1, §1.2].
- **Vault encryption** [tech §6.1]: XChaCha20-Poly1305 with associated data (PyNaCl), a random nonce per value, each
  value bound to `(vault version, user, connection, secret id, kind)`; a key-check row to tell a wrong key from damaged
  data; key file checks at every start (owner, mode, regular file, `O_NOFOLLOW`); refusal to generate a master key when
  encrypted values exist (start in "vault can't be opened" mode instead).
- Broker skeleton: credential injection proxy with per-connection allowlists (used by every connector from M4 on) [tech
  §1.5]. Its first user is the off-site copy (D63); `egress` and placeholders are M11b's.
- **Secret inventory** in Postgres (name, kind, connection, space, scopes, **allowed hosts**, created, last used,
  expiry, how to get it again); secure input fields rendered by the vault; values never shown [tech §6.1; features
  §18b].
- Master key rotation script [tech §6.1].
- The vault joins the updater's pre-update snapshot [tech §1.10].
- **Recovery kit:** generated with the master key, versioned and dated, written only on the host by
  `sudo jess recovery-kit` (D62), check-code confirmation, inbox reminder card while unsaved, regenerated when contents
  change [tech §2.8; features §4b].
- Data repo `data/` (`brain/`, `skills/`, `files/`, and the existing `theme/`) created, commits tagged by area
  (`brain:`, `skill:`, `script:`, `files:`, `theme:`) [tech §1.13].
- **Backups:** wal-g local tier with 7-day retention, nightly vault snapshot and data-repo git bundle, hourly off-site
  copy by `secrets` (D63) to any S3-compatible bucket through the S3 API only, a setup guide for R2 and B2 (D65), the
  first to use the shared guide [tech §5.6], no file uploaded twice, a write and read test at setup (D74), size watch
  with the cleanup decision card [tech §2.8].
- Restore levels 2–4: roll back to a time (passkey, swap, 7-day undo), `sudo jess restore` for a new machine (D64),
  start without the vault plus the **reconnect checklist** built from the inventory [tech §2.8].
- Monthly restore test on the host: a systemd timer runs `jess restore --test` [tech §2.8; D64].
- **Outside heartbeat:** "Jess alive" ping from the worker only when its checks pass, backup ping after each off-site
  copy, ping addresses as settings that `secrets` keeps (D82) [tech §1.15].
- Settings → Backups status (last local and off-site backup, size).
- Security self-check extended: vault and master-key file permissions, no secret in any container's environment except
  `secrets` [tech §1.18].

**Onboarding and settings:** recovery kit step; backups step (bucket and key in a secure field, size threshold, test
object, optional heartbeat, its addresses in ordinary fields, save updated kit) [features §4b]. Settings → Backups,
Connections → Keys and logins (the secrets of no connection, such as the bucket key) [features §18b]. Settings →
Connections after a restore: the reconnect checklist.
**Done when:** on a second VPS, `sudo jess restore` with the recovery kit brings back Jess within an hour; a restore
with a wrong master key starts Jess and shows the reconnect checklist; R2 refuses deleting a recent backup; a vault
value copied into another row fails to decrypt; deleting the key file never produces a new key over the old vault.

## M4 — Google and the calendar mirror
**Goal:** every calendar from every Google account in one busy view, and a Jess calendar Jess can write safely.
**Depends on:** M3, and the Google account tests, done on 01/01/27 ([google-setup.md](../research/google-setup.md),
section 9).
**Scope:**
- Google OAuth: a Personal app per personal account, an Internal app per Workspace (D69), calendar and contacts
  permissions only, a setup guide with test calls [tech §5.6]; several accounts, each attached to a space; tokens in the
  vault, calls through the broker [tech §5.1].
- **Provider interfaces** for calendars and contacts, with the Google REST adapter behind them (D67): the import rule
  and the contract tests; mail and files join in M10 and M14 [tech §5.1].
- Connections screen v1 (Google only): health (working, expiring, broken), one-tap reconnect that deletes nothing and
  finds the Jess calendar again, expiry warning cards [features §18b; tech §5.1, §6.1].
- `calendar_events` mirror from every account, a rolling copy (D68) with sync tokens, polling every minute or two,
  all-day / multi-day / out-of-office expanded to ranges, **fail closed** [tech §2.3; user-c §3.4–3.5].
- Jess calendar created per instance; writes atomic, refused if the event has changed, read back and compared, with
  undo; the broker refuses writes outside the Jess calendar and Jess's own events [tech §3.6, §5.1; user-c §10.3].
- Calendar conditions for the time engine: an event ended, an event changed; the count of changes each calendar's reads
  found as the change marker for skipping unchanged routines [tech §3.3, §3.1].
- Calendar event text written by other people marked untrusted from the start (enforced with taint in M8) [tech §1.3].
- Contacts (read only) and Places lookups (for item places), with an optional Maps key; without it, addresses are kept
  as typed [tech §5.1].
- Week view (read): Google colours, Jess blocks outlined and clickable; day view by default on the phone [features
  §19b].
- Nightly end-to-end suite started: Compose stack against recorded Google responses, Playwright on the PWA [tech §1.17].

**Onboarding and settings:** connect calendar step (Jess calendar created) [features §4b]. Settings → Connections
(Google; the Maps key under Keys and logins).
**Done when:** two personal accounts and one Workspace account feed one week view; pulling the network to one calendar
makes planning refuse with a reason; ending a sign-in, then signing in again, loses nothing and creates no second Jess
calendar, and so does removing the account and connecting it again.

## M5 — Scheduling: windows, rules, solver, travel
**Goal:** "plan my week" produces a collision-free plan on the Jess calendar that respects the user's real rules, with
undo.
**Depends on:** M4.
**Scope:**
- Windows: named weekly ranges with exceptions; inheritance space → project → mode → item; per-project caps;
  reachability windows on places, modes and items with no place (people in M9); the "when it can happen" line on each
  item [features §7; tech §3.6].
- Rule vocabulary (built-in types with parameters) and rule strength (hard, firm, soft; yours soft by default) [tech
  §3.6]. Custom rules come in M12.
- **Solver** (OR-Tools CP-SAT): objective order (hard → due dates at risk, then weekly objectives, then priority and
  urgency from slack → firm/soft → stability), rebalance before drop, drops only with your yes, firm-rule breaks as
  decision cards, 5-minute snap, ~5 s limit, reasons per block, unplaced items with reasons [tech §3.6; features §7].
- Solver tests: Hypothesis properties, regression weeks taken from the Hermes analysis, summer-time cases [tech §1.17].
- Many blocks per item; splittable work [tech §2.2].
- **Weekly objectives:** any item chosen for a week, in a tab of the week view or from its page, planned first by the
  solver, last week's unfinished ones suggested first [tech §3.5]; planning horizon setting; feasibility check further
  out.
- **What didn't fit:** one list on the week view with a reason and the ways out per task; an Inbox card only for one
  that would miss its due date [features §7].
- **Replan** button, blocks pinned when you move them, and the daily limit and breaks as rules with defaults [features
  §7; tech §3.6].
- Replan flow: sync all calendars, then solve, then report ("you moved 3 events; replanned around them") [tech §2.3].
- Daily conflict check that proposes moves (cards); blocks displaced by new appointments reported in one line [features
  §7].
- **Travel blocks:** Routes API with cache, mode rules (bike in your city, transit, taxi), buffers, written to the main
  calendar as busy, moving with the event [tech §3.7].
- Out-of-office events = fully off (no planning) until M17 [tech §3.11].
- Conservative capacity with a buffer (decision 9).
- **Today:** what must be decided today beside the day's plan, with its last-seen copy offline [DESIGN.md, Screens; tech
  §1.16].
- Week view: drag Jess blocks (through the command layer), windows as background bands, travel hatched, slack strip per
  day [features §19b].

**Onboarding and settings:** weekly windows step (draw and drag, all soft); first plan step (from items entered so far)
[features §4b]. Settings → Schedule rules (windows editor, how full a day gets, getting around, rules of the known
kinds); when a task or project can happen, on its page.
**Done when:** user C's real week (their windows, call blackout, lunch, business-hours personal tasks) plans without
collisions; moving a meeting in Google and asking to replan reflows the rest; every plan change undoes.
