# Jess — Technical spec §2: Data (agreed)

Part of the technical spec; see [00-overview.md](00-overview.md) for the file map and glossary. `§n` = technical spec
section; [features §n] and [user-c §n] are explained in the [spec README](../README.md).

## 2. Data (agreed)

### 2.1 Principles
- **Facets that code acts on are typed columns with constraints.** No JSONB for them and no generic key/value facet
  table. JSONB only for things code never decides on (UI hints, import leftovers).
- **Every write goes through a command layer** that records before/after values in a change set. One mechanism gives
  undo, the Activity timeline and "why did this change". The command layer also checks the caller's fence token (§1.5).
  What only follows something outside, such as the calendar copy, isn't written by commands (D77); nor is the note of
  each calendar write (D79).
- IDs are UUIDv7. Times are `timestamptz` in UTC; date-only values are dates in the user's time zone. `user_id` on every
  row, protected by row-level security (groundwork for multi-user); `space_id` is a plain tag.

### 2.2 Items
**`items`**, one table for every preset:
- **Identity:** `id`, `space_id`, `parent_id` (*contains*), `title`, `body` (markdown, rewritten over time), `preset`.
- **Lifecycle:** `state` (candidate / active), separate from `status` (not started, planned, in progress, waiting, done,
  paused, dropped). Nothing is deleted or archived: an unwanted item is dropped, with its children, in one change set.
- **Facets as columns:** `priority`, `owner`, `done_kind` (finite / ongoing), `due`, `estimate_min`, `mode`, `place_id`,
  `splittable`, `fixed`, `time_box`, `review_rhythm`, `jess_paused` (no work, chasing or reminders from Jess on this
  item).
- **Origin (immutable):** `origin_kind` (you, Jess breakdown, what Jess left for you, extracted, import, another agent),
  `origin_ref` (for extracted items, the source segment it came from, §2.9; for an agent's, its key, §1.20), `tainted`.
  Later links to sources (an item updated or supported by another source) go in `source_links`.

**Hierarchy:** at most one parent per item, so *contains* forms a tree and progress rolls up simply. Anything
cross-cutting uses *serves*. Links work across spaces; *contains* doesn't: an item always has its parent's space, and
moving it to another space moves everything under it.

**Next step** [features §3]: a query over an item's open descendants with no open child, leaving out what is blocked or
waiting; earliest block, then priority, then order. Worked out when read, never stored.

**Side tables:**

| Table | Holds |
|---|---|
| `item_links` | `blocks` and `serves` between items (many-to-many) |
| `agent_notes` | another agent at work on an item: the key, a link, when it lapses (§1.20) |
| `waiting_on` | who, what, nudge date. An item has an open one exactly while its status is waiting; `owner` is never changed by it |
| `measures`, `measure_readings` | KPI, target, method; history of values |
| `labels`, `item_labels` | life areas. A label is in use, suggested or declined; its name is unique per user, ignoring case |
| `places` | where an item happens, pointed to by `place_id`: where it came from (typed, home, a contact, Google) and its address; for a contact's, their name and their ID there; for Google's, only its ID and the words you typed to find it (D103). No position is stored |
| `week_objectives` | the items chosen for a week: `item_id`, `week` (§3.5) |
| `blocks` | planned slots: `item_id`, start/end or date only, kind (work / joint), Google calendar and event ids, solver run that placed it, whether you pinned it (§3.6) |
| `travel_blocks` | the way to an event or a planned block, or back: when and by which mode, or why there is no time for it, its event in the main calendar, whether you moved or deleted that (§3.7, D92) |
| `plan_runs` | each replan, each exception placed and the first plan as it was shown: its state, its result or why it was refused, and its change set (§3.6) |
| `new_tasks` | the tasks planning hasn't looked at since they were added (§3.6) |
| `seen_conflicts` | the blocks something else is on that were dealt with or asked about, so each is once (§3.6) |
| `passed_times` | the times a task had that passed without it being done, and whether an event was there, so each is dealt with once and put off can be counted (§3.6, §3.13) |
| `block_changes` | each planned time you changed: moved, longer, shorter or split, and its minutes before and after (§3.8) |
| `finished_tasks`, `day_times` | what happened to each task by the time it was done, beside its estimate as said; where each past day's time went (§3.8, §3.9) |
| `learned_ratios`, `learned_capacities` | how long things take against what was said, and how much gets done in a day, with how much each rests on (§3.8, §3.9) |
| `slow_burn` | how often an item was brought up and passed over, and whether you want it left alone (§3.13) |
| `plan_exceptions`, `avoided_times` | your yes to one rule not holding for one task, until a time; where a task had a block you deleted in Google (§3.6) |
| `kept_days` | the days you keep to your daily limit, whatever is urgent (§3.6) |
| `captures` | what you add until it is sorted: its text or file, where it came from, whether it is outside material, its state, and what you said beside it (§1.16) |
| `item_events` | update log, append-only: status changes, progress notes, comments; actor (you / Jess / system / another agent) and `run_id` |
| `body_revisions` | previous bodies, for undo. A save names the revision it started from; if that is no longer the current one, it is refused and the app shows both versions. Never merged automatically |

An item can have **many blocks** (splittable and multi-session work), unlike Hermes's one row = one slot [user-c §3.7].

**People** (D128) [features §16c]: `people` and `organisations` hold what code acts on: name, addresses and handles per
channel (each `confirmed` or `claimed`, with its source, §1.5), the brain page if there is one (D146), the keep-in-touch
rhythm, and for a person when they can be reached, as ranges in their own time zone (§3.6). `item_people` links an item
to the people it is with, and the item says whether it needs to reach them (D140). `contacts_made` has one row per
exchange (their address, channel, when, direction, link to the thread, event or source), so joining two people moves
none; last contact is the latest row at their known addresses. Prose stays in the brain page.

### 2.3 Calendar mirror and combined busy time
- `calendar_events`: a rolling local copy of all your Google calendars, from every account: 30 days back to 12 months
  ahead (D68), kept current with sync tokens (incremental, so cheap). A full read each night moves the range forward;
  one also follows when Google refuses a sync token. A sign-in that ends keeps its rows; removing the account deletes
  them (§5.1).
- **One combined busy view.** A hairdresser appointment on your personal calendar blocks work planning, and so does its
  travel. The solver always plans against every calendar and every travel block.
- **Always refreshed before solving.** You often move things around in Google and then ask Jess to replan, so every
  solver run first does an incremental sync of all read calendars, then solves. Changes found during that sync are shown
  with the result ("you moved 3 events; replanned around them").
- Also refreshed by polling (every minute or two) so views and conflict checks stay current.
- **Fails closed:** if any calendar can't be read, the solver doesn't run and says why [user-c §3.5].
- **Whose words:** an event's title, description and place are marked untrusted when stored, unless everything says you
  wrote it: you are its author, you or your own calendar run it, and no guest may rewrite it (§1.3). An event Google
  made from a mail is untrusted, though you are its author.
- Google stays the source of truth. Jess writes its own blocks (Jess calendar) and travel blocks (main calendar), and
  changes your own events only as an effect (§5.1, D119). `jess_calendars` keeps which calendar is its own, and
  `calendar_writes` what each write replaced (D79).

### 2.4 Runs, effects and decisions

| Table | Holds |
|---|---|
| `runs` | Every run: a wake's script (from M2), a model call or an agent run (§3.1). Kind, result and output, grants, network policy, tainted, status, cost, parent run, linked item or chat, lease expiry and current fence token, stored state for parked runs (§1.8) |
| `run_events` | Ordered event log per run (tokens, tool calls, status), replayed by the SSE streams (§1.16) |
| `run_sources` | Provenance: which items, brain pages, threads and files each run loaded (confidentiality check, §1.5) |
| `tool_calls` | Each tool call: arguments and result summary |
| `effects` | Side-effect journal: idempotency key, action, recipients, grant used, fence token, outcome (`done`, `failed`, `uncertain`) |
| `decisions` | Decision cards: the matter they are about and the state it was raised with (a dismissed one is raised again only when that changed, D161), template, payload, what the kind keeps with it (`about`), decide-by, expiry, answer, the run to resume |
| `approval_grants` | Single-use grants bound to an exact action and, for existing targets, the target's version at approval time (mirrored in `secrets`) |
| `declines` | A plain "no": action kind, target, time; lifted only for a run that answers a later message of yours (§1.5) |
| `chats`, `messages`, `message_pictures`, `chat_items` | Transient chats, the pictures sent in them and the items they link to |
| `change_sets`, `changes` | Undo and Activity |
| `notifications` | What was pushed or held, its kind, why, devices and channels, and whether it counted against the daily limit (§3.12) |
| `push_subscriptions`, `push_messages` | Web Push endpoints per device, gone with its session, and what waits to reach one |

### 2.5 Money
- `cost_entries`: **reserve then settle** (a worst-case cost reserved before each call, the real cost settled after).
  Tagged with space, project, item, routine, run and model. `allowances`: global cap plus optional allowances per space,
  project or routine.
- `purchase_orders` (what you approve, §6.4), `purchases`, `purchase_budgets`, `purchase_budget_links`: purchases as
  exact records with merchant, amount, the shop's confirmation and the budgets they count against [features §19, §21].
  Amounts are in minor units with their currency.

### 2.6 Working agreement and spaces
- `users`, `spaces` (name, accounts attached; its windows are a rule, §3.6).
- `trust_rules`: connection × action × space, optionally for one recipient → ask / tell / silent, with its ceiling
  (money, sharing or deleting a file in Drive: ask; deleting anything else: tell). The list of actions comes from Jess's
  own tools and each connection's tool list, so it grows by itself; **an action with no rule asks**, including one a
  connection adds later. A rule comes from the tick on a card, from your yes to an offer to add a kind of thing without
  asking (D134), or from the page What I can do alone, never from a run (D117).
- `work_kinds`: the kinds of work Jess learned to take, per space: a short name and what belongs to it, both written by
  Jess (D195). Its trust rule has the action `work.<id>`, never past "tell". For each offer, a model answers with the id
  of a kind there is, or a new name; code then reads the level. A new kind asks, and so does work found in someone
  else's words, unless you allowed that kind by your own answer (as D134). The answers in a row are counted by code,
  from the cards. An allowed kind lets a run start and nothing else: every effect in it goes through §1.5.
- `agreement_docs` with revisions: "how to work with me", with its two headings (D112), one for you and optionally one
  per space, and the optional soul file. Each has a size cap. Nothing is extracted from them for code to act on: a
  strict rule in them becomes a schedule rule through a card (D106).
- `settings`: instance settings including update mode, the kinds that may notify and the daily limit, if any, your name,
  home place, home time zone, locale last reported by the app, an optional region override for formats, keyboard
  shortcuts, whether keys show on buttons, and whether the theme is on (§1.19).
- `windows` and `opening_hours` (of a place, an item or a mode), with their `time_ranges`; `rules` and `rule_windows`,
  an item's own windows, days and weekly maximum included (§3.6, D88). `travel_rules`, how you get around and the
  buffers (§3.7). Rule strengths, trips, time off and time-engine tables: §3.

### 2.7 Undo
- One undo for anything recorded in a change set, including Jess's bulk adds ("added 8 tasks · undo") and plan changes.
- **One rule (D53): a change set can be undone only while every value it wrote is still the current one.** Undo puts all
  the old values back, as a new change set, or does nothing. No partial undo, no undo stack, no redo.
- The undo line and its key act on the last action only. Anything older, yours or Jess's, is undone from its Activity
  entry; once something in it has changed, the entry says "Changed since" in place of Undo.
- Written once, in the command layer, never per feature. A test runs every command, undoes it and compares the result
  with the start.
- **Calendar writes are part of the change set:** its undo puts the events back at Google with the rows, all or none,
  and is refused when one changed there since (D79).
- Effects already done in the outside world (an email sent) can't be undone; Activity shows what happened.

### 2.8 Backups and restore

**Git is version history, not a backup**: it lives on the same disk. Everything marked "backed up" in §1.13 goes
off-site: the database, the vault, the data repo and the source store. Not backed up: workspaces (temporary), the GBrain
index (rebuilt from the brain), container images (pulled again), and the vault master key (§1.13).

**Only secrets are encrypted by Jess.** The bucket is private and trusted; the database dump, WAL and data repo go there
as they are (R2 encrypts stored data at rest on its side). The vault is the exception: it is already encrypted with the
**vault master key**, which never goes to the bucket. It lives only as a root-only file on the VPS and in your
**recovery kit**. So:
- The bucket's access key gives read access to your data (not your secrets): it's stored in the vault, scoped to that
  one bucket, and kept in the recovery kit.
- Someone who gets root on the VPS gets everything, backups or not; no design avoids that for a running server.
- Losing the master key still lets you restore everything else (database, brain, skills, files), and the secret
  inventory (§6.1) then walks you through re-entering the secrets.
- Losing the recovery kit isn't fatal for the data: you can create a new bucket key from your Cloudflare account; only
  the secrets would need re-entering.

**Two tiers: local first, off-site as a copy.**

| | Local (on the VPS disk) | Off-site (R2 bucket) |
|---|---|---|
| Purpose | Fast "roll back to an earlier time" | Survive losing the VPS |
| Database | wal-g saves each file of changes as Postgres closes it (cheap, no network): when it is full, just before each off-site copy, and 65 minutes after the last one at most. Plus a nightly full backup | The local backup folder is copied up **hourly** (setting: 15 min to daily) |
| Vault, data repo, source store | Nightly snapshot / git bundle, with the repository's LFS objects beside it (§4.9); source files never change, so new ones are simply copied | Included in the copy |
| Kept | Every full backup of the last 7 days, the last 7 nightly ones at least, and the changes between them, pruned automatically (wal-g's built-in retention) | Everything; **never deleted automatically** |
| Worst-case data loss | None while Postgres still runs (its last changes are saved first); up to about an hour if `db/` alone is lost, by a damaged disk or a mistake | Up to the copy interval (default 1 hour) |

**Off-site deletion rules (no code can wipe the backups):**
- **Bucket lock:** you add it, following the guide: an R2 lock rule on the backup prefix (e.g. 30 days) makes R2 itself
  refuse to delete recent backups, whatever any code or a stolen key asks. Jess doesn't check it (D74).
- **No automatic deletion.** R2 lifecycle rules only expire by age, which would delete everything after an idle period,
  so the guide tells you to add no expiry rule. Jess doesn't check it (D74). Jess never prunes off-site backups on its
  own.
- **Size watch:** Jess tracks the size of its own backup prefix against a threshold you set (the R2 free quota may be
  shared with other uses). Near the threshold it shows a decision card ("Backups use 4.6 GB of your 5 GB limit. Delete
  backups older than a month?"). It proposes keeping the last month by default, which "Change it" widens; backups under
  the bucket's 30-day lock are never proposed. A backup from the last 30 days is never deleted, whatever is asked, nor
  what the kept period is restored from. After a no, or no answer, it asks again at the next tenth of the limit. How a
  yes is carried out: D75.
- Local pruning is fine to automate: the off-site copy keeps everything.

Other rules:
- **Who does what:** wal-g runs beside Postgres and writes only the local tier, with no network: Postgres archives its
  changes with it, and the `backups` container makes the full backups (D72). `jess` bundles the data repo, and `secrets`
  writes the vault's snapshots, the one folder of `backups/` it may write. The off-site copy runs in `secrets`, which
  holds the bucket key and is the only container that reaches the internet; it mounts `backups/` read-only. `jess` never
  holds the bucket key (D63).
- **Backups use the S3 API only, never a provider's own API or SDK** (D65). Any S3-compatible bucket works; R2 and B2
  differ only in the setup instructions written for you. A test fails on a provider-specific client or address in the
  backup code. Setup tests one thing, that the key can write an object to the bucket and read it back; a bucket that
  fails is refused. The copy never deletes anything there.
- **How many files (D186):** a file already sent is never sent again. With nobody using Jess, its own bookkeeping (the
  worker's tick, the queue's heartbeat, the copy's own run) still makes one small file of changes for each copy: 24 a
  day by default, or one about every hour with no bucket, beside those of the nightly full backup. Never one a minute.
- **Every copy has every change made before it began:** `jess` closes the file in use and waits until it is saved, then
  asks for the copy. If it can't be saved, the rest is copied and the run fails.
- **Going back doesn't depend on the files:** each change in them has its time, so any moment inside a file can be
  restored.
- **Off-site target:** Cloudflare R2 by default (free tier covers a personal instance), Backblaze B2 as the alternative;
  at a different provider from the VPS. The data repo goes there as a git bundle, not to a code host.
- The updater's pre-update `pg_dump` (§1.10) is part of the local tier.

**The recovery kit is part of onboarding** [features §4b]:
- Generated on first run, together with the vault master key. **It is only ever written on the host, by root:**
  `sudo jess recovery-kit` writes the current kit to a root-only file and prints it, and no container but `secrets` ever
  holds the master key. A kit served by the web app would pass through `jess`, which serves the page, so a compromised
  `jess` could take the master key and open the vault snapshots in `backups/` (D62). Onboarding shows it as its own
  step: the command to run, then a field for the kit's **check code**.
- **The check code** proves you saved the current kit, not an old one or none: six random letters on the kit's last
  line, new with every version. Jess stores only their hash; typing them marks that version as saved and closes the
  reminder card. Jess explains in one sentence why: without it, your saved connections and keys can't be restored after
  losing the server.
- If you skip the step, Jess keeps a "Recovery kit not saved" card in your inbox until you do.
- **Regenerated whenever its contents change** (bucket added or changed, master key rotated); an Inbox card asks you to
  run the command again and type the new check code. The kit carries a version and date, so you can tell which one is
  current.

**Backup setup (during onboarding or later, Settings → Backups):**
1. Follow the guide for R2, B2 or another provider (§5.6): create the bucket and an access key limited to it, add the
   lock rule on the backup prefix, and add no rule that deletes files.
2. Enter the bucket's S3 address, name and key in a secure vault field and set the size threshold. Jess writes a test
   object and reads it back; a failed test names the step that fixes it and says that nothing was saved. The address is
   taken as the provider gives it: `https://` and a final `/` are left out, and a single name after it fills in the
   bucket's, or Jess asks which one when another was typed. Anything else after it is refused, and so is `http://`. A
   passed test saves the bucket, and the page says so.
3. Optionally add the outside heartbeat checks (§1.15).
4. Save the regenerated recovery kit, which now includes the bucket access.

**Health:** a backup failure is "a failure of something you depend on", so it notifies you [features §22], and the
outside heartbeat (§1.15) catches it even if Jess is down. Settings → Backups shows the last successful local backup and
off-site copy, and the off-site size. A monthly restore test runs on the host, where Docker is (no container may start
containers): a systemd timer runs `jess restore --test`, which restores the off-site copy into a throwaway container,
checks row counts and reports the result to the API as the updater does; a failed test also notifies.

**Restore, four levels:**
1. **A mistake in Jess:** undo (§2.7). No restore needed.
2. **Roll Jess back to an earlier time** (Settings → Backups → Go back to an earlier time): pick a time, confirm with
   any of your passkeys (§1.9). The risk accepted: a compromised `jess` can start it alone, and it can be undone for 7
   days (D175). The host updater carries it out, as it does an update: it restores the database to that moment into a
   new database while Jess still runs, drains, reverts the data repo to its commit at that time, and swaps. A failure
   before the swap changes nothing; one after it returns to what was left. Points in the last 7 days come from the local
   tier (fast); older points from off-site (slower). The database you left stays on the VPS disk for 7 days, so the
   restore itself can be undone, with your passkey too. A full backup follows each one, so any later moment has its own
   to start from. Logged in Activity. The passkeys and sessions also stay as they are now: a passkey you removed must
   not sign in again. So do the devices that take notifications (§3.12), which follow their session. **The vault is not
   rolled back:** secrets stay as they are now, since a rolled-back vault could bring back a token you revoked. The
   secret inventory, which is in the database, is carried over at the swap and then follows the vault, so the two always
   agree.
3. **The VPS is gone:** on a new machine, install Docker and Tailscale, then install the host tools and run
   `sudo jess restore` with the recovery kit (D64). It creates the `jess` host user and folder permissions (§1.14),
   pulls the same image version, restores the latest off-site copy of the database, vault, data repo and source store,
   rebuilds the brain index, and starts Jess. The bucket says which release made the backups: another release's host
   tools stop and name the command to run. Passkeys work at once when the new machine has the old one's name on the
   tailnet; otherwise a setup code makes a new one (§1.9). Expect to lose at most the copy interval (default 1 hour) and
   be back within an hour. Connections whose tokens can't be refreshed show "reconnect" on the Connections screen.
4. **The vault can't be opened** (master key lost, vault file damaged): Jess starts anyway with everything else intact
   and opens the **reconnect checklist** built from the secret inventory (§6.1): one line per missing secret with what
   it was for and how to get it again. Nothing that needs a missing secret runs until it's back. New values need a new
   vault, which you start on the host with `sudo jess new-vault`, never Jess by itself (D73); the old one is kept beside
   it.

### 2.9 Sources and ingestion
One messy piece of outside material (a meeting transcript, an email thread, a document) can touch several items,
projects and people. It is recorded as a source, split into segments, and its extracts are routed to items and the
brain; the raw content stays out of every default context [features §5b].

| Table | Holds |
|---|---|
| `sources` | One row per ingested source: kind (email thread, meeting transcript, document, photo, pasted text), provider and connection, external id, storage mode (`reference` / `snapshot`), content hash and path in `sources/` (snapshots only), occurred at, participants (linked to brain people where matched), space, ingestion status, `tainted` (always true) |
| `source_segments` | One row per topic: source, span (character offsets, or start and end time for transcripts), its text (of a `reference` source the excerpt alone, with the hash of the words there), short summary (tainted free text), classification, the project or person it belongs to |
| `source_reviews` | The going through of a source: its state, the capture whose card shows what was found, and of a thread the emails gone through already, how many it had and when the first and the last came, as its last run read it, and whether it was asked for again meanwhile |
| `source_links` | Many-to-many between segments and items or brain pages, with a relation (`created`, `updated`, `evidence`) and the short excerpt the link relies on |

- **Storage mode per connection**, chosen at connect time with a suggested default: `reference` for Gmail and Drive
  (attachments included); `snapshot` for note-taking apps, uploads, photos of paper documents, pasted text, and
  providers whose history expires (e.g. Slack on a free plan). Reference sources keep the external id, hash and the
  excerpts in `source_links`, so a linked item stays understandable if the original is deleted.
- **Source store:** the `sources/` folder (§1.13). Files named by SHA-256: the original (PDF, image, transcript), as it
  was added. Its extracted text is in `source_segments`, in the database, where it is searched (D152). Written only by
  `jess`; no other container mounts it; never indexed by GBrain. **Kept forever for now:** Jess has no retention rule
  yet. The only data deleted by design is voice audio after transcription (§6.3) and temporary workspaces (§1.7).
- **Pipeline**, each step on the lowest rung that works [features §2]:
  1. Fetch, snapshot if the storage mode says so, extract text (script; vision role for photos and scans, speech for
     recordings). A file is parsed in a process of its own, with no network, no secret, no database, and limits on time,
     memory and size (D149, D152); other kinds are read in the sandbox, by a script written once for the kind, by a run
     that gets how the file is built and never its words (D188). The injection classifier runs over it (§4.4).
  2. **Segment** (reader, structured): spans and a summary per topic.
  3. **Classify** each segment (reader, structured), as an enum: nothing to do, brain fact, task for you, task for Jess,
     promise you made, promise made to you, work Jess offers, reference.
  4. **Route:** code searches items, projects and brain people and organisations for each segment and builds a
     shortlist; a reader picks from it (update an existing item, new candidate under a project, new project) or says
     nothing fits. The source itself never becomes an item; only what was said in it does.
  5. **One review card per source**, grouped by project, with defaults and batched answers [features §9b]. Answers apply
     through the command layer: updates become `item_events` and body changes with a source link; new items follow the
     candidate and trust-ladder rules per source kind [features §3].
  - Every step follows the reader rules (§1.3): typed output, tainted free text, no tools, no network.
- **Opening the original:** a `read_source(source, segment?)` tool reads the snapshot, or fetches a reference through
  `secrets`. It is untrusted content, so the calling run becomes tainted (§1.3). The context builder never loads sources
  by default; for an item it adds only the excerpts linked to it (§4.5).
- **Search:** a `search_sources` tool over a Postgres full-text index (snapshot text, segment summaries, excerpts), in
  several languages at once since nothing says which a file is in, plus the provider's own search for reference sources
  (e.g. Gmail search). Results are excerpts with links; reading them taints like `read_source`.
- **Provenance per segment:** `run_sources` records segments, not whole sources, so the confidentiality check (§1.5)
  judges each topic by its own project or person.
- **Triggers:** ingestion is a job that a routine or a chat can start. Schedules are routines you ask for (after every
  meeting = a condition on the calendar event ending and the provider's note being available; daily; on demand) (§3.1,
  §3.3). Re-ingesting the same source matches by external id and hash; no duplicates.
