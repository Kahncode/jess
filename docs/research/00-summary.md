# Jess competitor research: summary

Researched 2026-12-13, from docs. **Updated 2026-12-14 with a source-code review of nod, Hermes and OpenClaw** (section 0). Where the code contradicts a docs-based claim, the code wins; corrected claims below are marked **[code: …]**. The per-product files ([nod.md](nod.md), [hermes.md](hermes.md), [openclaw.md](openclaw.md)) now include the code findings: corrections inline and a "Source code review" section with citations. This file holds facts and options only and makes **no spec decisions**. Each claim names its source file as `[file]`. URLs are kept where they matter, and the full URLs are in the source files. **Flags:** ⚠ uncertain or unverified, 🏷 vendor, competitor-written or sponsored source.

---

## 0. Code-level update (14/12/26)

Three agents read the source of nod (`main`, 14/12/26), Hermes (`776a61c`) and OpenClaw (`97c331a5`). Their reports have file and line citations, and the key ones were checked by hand.
- The code findings, with file and line citations, are merged into [nod.md](nod.md), [hermes.md](hermes.md) and [openclaw.md](openclaw.md) (inline **[code: …]** corrections and a "Source code review" section).
- [code-critique.md](code-critique.md): the three critiques merged and ranked, with the disagreements and the call made on each. These are recommendations to discuss, not spec decisions; the spec was not edited.

### What the code showed

1. **nod's permission check is the approver, not a reviewer.** It sees only the owner's messages, scheduled instructions and rules, plus the action and its exact arguments. It returns `{run, source}` citing the owner words that cover the action. Code validates that citation and stores the quote as the audit basis. With Jev, the decision is ~25 predicate questions combined by a gradient-boosted tree shipped as JSON, with hard vetoes in front. Undecided checks in background work throw: nothing runs. 445 eval scenarios, including held-out FR and ES approval phrasing. [nod §12.3]
2. **nod's agent cannot write memory.** A separate curator reads only owner messages at least 10 minutes old. It rejects inferred facts whose quote isn't a verbatim substring of an owner message. That is the mechanism behind "0 of 216 false memories". [nod §12.9]
3. **nod's vault:** AES-256-GCM with associated data binding each value to owner, origin and entry id. The key comes from the macOS Keychain, a checked 0600 file or an env var. nod refuses to create a new key when encrypted data already exists. The CVC is never stored, and payments are bound to card version, shop origin, page, field origins, submit control, amount and currency. [nod §12.2]
4. **nod's sandbox has open public internet** (only private ranges are blocked); every bash command goes through the trust check. Docker containers, not a VM. [nod §12.6]
5. **Hermes approvals only cover shell syntax** (~155 regex rules, an LLM guard for flagged commands only). Nothing gates effects like sending email. Unattended runs allow anything unflagged. This is the code-level cause of the unapproved send in user C's setup: the Google skill requests `gmail.send` and sends through a plain script call. [hermes §9.1.1, §9.1.3]
6. **Hermes's self-learning loop** runs every 10 tool iterations on the main model, reads the whole transcript (untrusted content included), and writes skills directly. Agent-written skills aren't scanned and writes aren't staged by default. No draft/tested state, no evals. Its review prompts are the most valuable part to study. [hermes §9.3, §9.4]
7. **Hermes has a credential-swapping egress proxy (iron-proxy) and a model-blind browser vault**, both off or optional by default. Its file guards are documented in code as "NOT a security boundary". [hermes §9.1.5, §9.1.6]
8. **OpenClaw stores secrets in plaintext**, runs shell commands on the host with no prompt by default, and has the sandbox off. Once enabled, its sandbox defaults are strong (network none, read-only root, cap-drop ALL). It has a good sentinel pattern: sandboxed jobs get sealed placeholders, and a proxy swaps in the real secret only for that secret's allowed hosts. [openclaw §9.1]
9. **Many OpenClaw controls are prose, not code.** "Blocked after 3 repeats" has no counter, the agent can resume its own goal and reset its budget, Lobster approvals are a model-set boolean, and oversized AGENTS.md policy is kept by regex on "must/never". [openclaw §9.3, §9.4]
10. **None of the three has a hard spend cap in core**, and none tracks taint: untrusted content is only wrapped in markers, and the run keeps all its tools. [nod] [hermes] [openclaw]
11. **Useful numbers from the code:** OpenClaw's hybrid search is ~300 lines (vector 0.7 / keyword 0.3, MMR 0.7, 30-day decay); its skill lint caps (description ≤160 bytes, body ≤12 KB); wake retry backoff 30 s → 60 m; Hermes approval timeout 300 s (60 s was too short for phone taps); Hermes core memory caps 2,200 + 1,375 characters. [openclaw §9] [hermes §9]

### Corrections to the docs-based research

| File | Said | Code shows |
|---|---|---|
| nod.md | Runs in "a private virtual machine" | Docker containers; sandbox has open public internet |
| nod.md | Permission check is a reviewer that "can make mistakes" | It approves when owner words cover the action; code validates the cited source |
| hermes.md | Smart approvals rate every action's risk | The guard sees only regex-flagged shell commands; unattended runs allow anything unflagged |
| hermes.md | Background review "proposes or stages" skill patches | It writes directly; staging is off by default |
| hermes.md | `--max-budget-usd` may exist | It doesn't; no spend cap in core |
| hermes.md | Docker: all capabilities dropped | Three are added back; network on by default |
| openclaw.md | Approvals don't reach chat channels | Exec approvals are forwarded to Telegram, Slack and web push, for approvers |
| openclaw.md | Secrets not covered | Plaintext in the database |
| openclaw.md | Goals: blocked after 3 repeats | Prompt-only; the agent can resume and reset its budget |
| openclaw.md | Skill Workshop changes are announced | Notices off by default; mode `auto` |

---

## 1. Key findings

1. **No product treats profiles as a security boundary.** Hermes says "profiles are not sandboxes" and shares the OS home by default. Grok Bot says separate Bots are "not a security boundary" because they share one cloud computer, its credentials and the connectors. In OpenClaw, cross-agent session access is on by default. Claude Duet ties memory to the account. [hermes] [grokbot] [openclaw] [duet] [themes §1]. The one isolation failure on record is Iris (hosted Hermes): leftover beta memory leaked other users' details into 7 replies, and the leak came back after the first fix [others] 🏷 (eesel review). This supports Jess's Postgres RLS plan, and it also shows that leaks happen in the memory layer.
2. **The two biggest open-source harnesses both reworked their heartbeat in late 2026.** OpenClaw retired HEARTBEAT.md in favour of "automation jobs", and the migration dropped duplicate suppression [openclaw]. Hermes folded `/heartbeat` into `/loop` and points users to cron for durable schedules [hermes]. Separately, every product now separates batched ambient checks from exact-time jobs [openclaw §2, themes §3].
3. **"Code first, LLM only when needed" is now the standard design for wake-ups.** Examples: the heartbeat2 5 s deterministic poller, Hermes `{"wakeAgent": false}` pre-run gates and script-only jobs, nod watches that skip a run when the source hasn't changed, Comma "Loops" (agent-written watcher code that wakes the model), and Motion's LLM-free scheduler [hermes] [nod] [others]. OpenClaw's own figures say isolated or light-context runs cut tokens from about 100K to 2–5K per run [openclaw].
4. **nod (n8n) is the closest single reference for Jess.** It is single-user, uses Telegram, Postgres + pg-boss, one process plus sandbox and browser containers, and keeps keys out of the containers. Its budget controls are the strongest found: a $200/month hard stop applied *before* model calls, a check-in after every $5 spent per task, and a cost estimate for each schedule [nod]. ⚠ Its trust numbers (0/678 unauthorised runs, 93.2% LongMemEval-S) are n8n's own benchmarks 🏷. A reviewer calls its approval check "a useful boundary, not a guarantee". **[code: the check approves via cited owner words, and the sandbox has open internet; see §0.]**
5. **Most products have no hard spend cap in core.** Hermes and OpenClaw have none (Hermes relies on the community budget-leash plugin, and OpenClaw only has goal token budgets) [hermes] [openclaw]. Lindy and Grok Bot caps don't stop runs already in flight [others] [grokbot]. Hard-cap patterns that do exist: nod's pre-call stop, Open Personal Agent's reserve-worst-case-then-settle ledger with $5/day, and Pydantic AI `SpendLimits` with run/conversation/day/month windows (the request that crosses the line still completes) [nod] [others] [themes §4]. **[code: confirmed no cap in Hermes or OpenClaw core; `--max-budget-usd` does not exist; OpenClaw goal budgets can be reset by the agent.]**
6. **The approval model is converging on tiers by action type**: reads and drafts run freely, writes are checked, and sends, payments, signing and deleting always ask. Examples: nod, Duet, OpenDuet, Dots and Grok Bot [nod] [duet] [dots] [grokbot]. The strongest variant is nod's separate permission model, which sees only the user's words and the proposed action, never the pages or emails read [nod]. OpenDuet routes every action through one policy gateway with an audit record [duet].
7. **Hermes has the reference skills lifecycle**: SKILL.md (agentskills.io), progressive disclosure L0–L2, patch-first writes, a background review on a cheap model, `write_approval` staging, and a curator with stale/archive states, pin and lock, backups, and protection for skills referenced by cron jobs [hermes]. Research warns that **self-generated skills don't help on average (about −1.3pp), while 2–3 focused curated skills help most (+18.6pp)** [themes §2, SkillsBench ⚠ internal inconsistencies]. Snyk found 13.4% of hub skills had critical issues [themes §2] 🏷. **[code: the review runs on the main model by default, writes skills directly, and has no draft/tested state; staging is off by default.]**
8. **Enforcement in code, prose in the profile.** Claude Code docs: memory files are "context, not enforced configuration", and hooks do the enforcing [themes §1]. Products that write policy as prose (OpenClaw standing orders in AGENTS.md) are criticised for it [openclaw]. **[code: OpenClaw shows the failure concretely; see §0 item 9.]**
9. **Proactivity works best as "offer, then human accepts."** Grok Bot's check-in proposes "Suggested routine" cards and never sets one up by itself. Saner suggests, then waits for "Apply All". Duet asks with a recommendation and keeps working on the parts that don't need approval [grokbot] [saner] [duet]. Research supports 3x/day batching over hourly alerts or none (Fitz) and a cost-weighted threshold for interrupting (Horvitz, PRISM) [themes §3].
10. **Strict output contracts keep chat low-noise.** Examples: nod's "every task ends as an answer, a question, or what stopped it", Hermes `[SILENT]`, OpenClaw `NO_REPLY`/`record_result(no_change)`, Poke's silent delegation plus wait tool, and a failure path that always breaks through [nod] [hermes] [openclaw] [others]. **[code: nod enforces it as a turn-status machine, not by parsing text; Hermes's `[SILENT]` needed fuzzy matching because models mangle it.]**
11. **Nobody has a real GTD or goal model.** Hermes, OpenClaw, Dots, Grok Bot and nod have no native task/project model. Saner is GTD-lite (Overdue/Today/Later, project notes). Goals exist only as OpenClaw's per-session goal tool and Muse's Goals view. GTD AI is a task backend with no agent [hermes] [openclaw] [saner] [muse-town] [others]. Jess's Postgres task engine is a real differentiator, and there is little to copy.
12. **Telegram approvals are a gap.** OpenClaw never sends automation approvals to chat channels [openclaw]. Hermes does support Telegram buttons and `/approve`, with a 300 s fail-closed timeout [hermes]. Poke counts emoji reactions as yes/no [others]. **[code: OpenClaw does forward exec approvals to Telegram, Slack and web push, limited to approvers.]**

---

## 2. Comparison table

| Product | Open source? | Scheduling and wake-ups | Skills | Profiles / isolation | Check-in and approval UX | Budget controls | Tasks / calendar |
|---|---|---|---|---|---|---|---|
| Hermes [hermes] | MIT | Cron (60 s tick), `[SILENT]`, script-only jobs, `wakeAgent:false` gate; heartbeat2 plugin poller | Reference: SKILL.md, auto-create, curator, write approval | Profile = full home dir, one bot per profile; not a sandbox | Smart/manual approvals, 300 s fail-closed, Telegram buttons | No core cap; budget-leash plugin ⚠ | Kanban for agents; no GTD; Google Workspace skill |
| OpenClaw [openclaw] | MIT | Automation jobs (heartbeat retired), activeHours, idleOnly, NO_REPLY | Skill Workshop (agent-written, undo), ClawHub | Agents + bindings; cross-agent access on by default | Exec approvals go to apps, not chat **[code: also forwarded to chat]**; goals stop as `blocked` | Usage tracking; goal token budget only | None native |
| nod [nod] | Apache-2.0 | NL schedules, watches skip unchanged runs, quiet hours 22–08 | Self-written procedures (format undocumented) **[code: post-task curator, loaded as untrusted, stale after 2 failures]** | "Profiles" mentioned, undocumented | Tiered; separate permission model; lettered cards | **$200/mo hard stop, $5/task check-in, receipts** | Via app integrations only |
| Claude Duet [duet] | Closed | Morning brief + check-ins every few hours; NL routines | Uses account skills | Account-level, shared with Claude | Cards with a recommendation; always asks before paying; works around pending approvals | Plan limits; proactive work pauses at limit | Tasks/Make tabs; Gmail/Calendar |
| OpenDuet / OpenMuse [duet] | MIT (needs CopilotKit Intelligence) | Routine worker; durable task engine | `/` skills; "Automatic Learning" ⚠ | Per-tenant package folder | Single policy gateway + audit; ask/always/refuse | None | Task states Working/Review/Needs input/Failed |
| Dots [dots] | Closed | Always-on, idle read-only research, 30-min recurring tasks | "Reusable skills" (no detail) | Primary + specialist dots, own credentials | Custom Rules allow/block/ask; auto-review | Plan tier only ⚠ pricing conflicts | Tasks view; connectors |
| Grok Bot [grokbot] | Closed | Routines (time/event), auto poll→event, pauses when the user is absent | Six-part template, "Teach a task" | Personas over one shared computer; not a boundary | Offers routines; Allow once/Always/Deny; cards expire after 30 min | Weekly pool; cap doesn't stop in-flight runs ⚠ pricing conflicts | Calendar read in check-ins |
| Saner [saner] | Closed | User-set proactive schedule | None | One workspace | Suggest → "Apply All"; brief + Nightly Review | Tiers + credits | Overdue/Today/Later, Focus Box, 2-way GCal |
| Muse / Town [muse-town] | Closed | Goal-first / email-native routines | n/d / none | n/d | Sentinel read/write split / n/d | Plans / credits 🏷 (Vellum) | Goals + Feed / inbox |
| Comma [others] | AGPL-3.0 | Agent-written Loops wake the model | n/d | Isolated process per agent | Needs Review state; pre-logged side effects | n/d | Persistent Tasks |
| GAIA [others] | PolyForm NC | Cron + events | Agent Skills + procedural memory | One account | Autonomy dial, tiered notifications, quiet hours | n/d | Todos, meeting briefs |
| Poke [others] | Closed | Email/cron triggers | Recipes | n/d | Silent delegation, wait tool, emoji approvals ⚠ (leaked prompt) | Credits | Email/calendar |
| Lindy [others] | Closed | Scheduled jobs, dry-run | Agent builder | Per-teammate | Per-action require/auto/hide | Soft per-teammate caps | Daily brief |
| Open Personal Agent [others] | Apache-2.0 (skeleton) | Cron, Workflows | n/d | Per user | n/d | **Reserve worst case, $5/day cap** | n/d |

---

## 3. What to borrow

### Wake-ups and scheduling
- A deterministic gate before any LLM call: Hermes `wakeAgent:false` pre-run scripts and script-only jobs; nod watches that skip when nothing changed; Comma Loops [hermes] [nod] [others].
- Silence tokens and structured no-op results: Hermes `[SILENT]`, OpenClaw `record_result(no_change)`. Failures always deliver [hermes] [openclaw].
- Per-job policy: `activeHours`, `idleOnly`, owner-only delivery, model and effort pinned per job (the agent cannot repoint it), revision-guarded scratch [openclaw] [hermes].
- Preflight checks before spending tokens; one alert per incident with a 6 h reminder; a review nudge after 3 failures [hermes].
- The heartbeat2 no-op governor (backs off empty wakes, suggests a watcher, then pauses) and a mute after 2 unanswered messages [hermes].
- Pause routines when the user has been away; convert report-only polling to event triggers and announce it after the fact [grokbot].
- Cost estimate when a schedule is created; quiet hours that hold nudges while requested deliveries still arrive on time [nod].
- Dry-run or "Test" for new scheduled jobs [others: Lindy] [grokbot].
- **[code]** Retry backoff 30 s → 1 m → 5 m → 15 m → 60 m; sticky "blocked / needs attention" until progress; condition scripts that return `{fire, state}` with small persisted state [openclaw §9]. Per-matter fingerprints so the same issue isn't raised twice [nod §12].

### Skills
- The Hermes lifecycle: patch-first writes, L0–L2 disclosure, a background review on a cheap model, `write_approval` staging, a curator (stale at 14 d, archive at 30 d ⚠ the docs also say 30/90), pin and lock, and skills used by cron jobs protected [hermes] [themes §2].
- A six-part skill template that includes **"what needs approval"** [grokbot].
- Agent-written skills in a separate, lower-precedence directory with undo [openclaw].
- Procedural memory with "gotchas" [others: GAIA]; skills from a finished task or a demonstration [grokbot].
- Evals per skill, and promotion from draft to active only after verification (SkillsBench, Voyager) [themes §2].
- **[code]** Hermes review prompts (grounded facts only, "do not capture" list, patch before create, read-before-write in the tool) [hermes §9.3]; OpenClaw's one-change-per-review and lint caps [openclaw §9.6]; nod's learned skills loaded as untrusted and staled after 2 failures [nod §12.10].

### Profiles and boundaries
- A per-profile package folder (agents, skills, channels, model) over one harness [duet: OpenDuet].
- Bindings `(channel, account, peer) → agent`, most specific match wins [openclaw].
- A primary agent plus specialists, each with its own credentials and tools [dots] [others: Carly].
- Layered instructions (managed → user → project), as in Claude Code [themes §1].
- Agent notes kept apart from task text; undo and version checks on agent mutations [others: GTD AI].

### Check-ins and approvals
- Tiered actions plus a separate permission model that never sees untrusted content [nod]; deterministic rules in front of it, since the model check can be wrong [nod §9].
- Decision cards **with a recommendation**; keep working on everything else while approval is pending [duet].
- Ask-first rules beat allow rules; a small, capped rule set; approval cards expire [grokbot]; prompts time out and fail closed [hermes].
- Background email goes to draft only [grokbot] [others: GAIA, Poke].
- Standing orders: scope, triggers, approval gates, escalation; Execute-Verify-Report with up to 3 attempts; trust widened over time [openclaw].
- LangChain notify / question / review modes plus an Agent Inbox of open items [themes §3].
- Goal semantics: continue after each settled turn, `blocked` after 3 repeated blockers, explicit resume, no nagging [openclaw]. **[code: only prompt text in OpenClaw; would need enforcing in code.]**
- **[code]** nod's cited-source approval, Jev predicates + tree, eval corpus; turn fencing and target re-verification before running a confirmed action; a 0.99 threshold for free-text yes/no [nod §12]. Hermes's denial breaker (stop after 3 denials) and "escalate on empty guard output" [hermes §9].

### Budget
- Monthly hard stop before model calls; started work finishes; messages still reach the agent so the user can raise the limit [nod].
- A spend check-in per task ("$5 since your last message, continue?") [nod].
- A reserve-then-settle ledger with a daily cap [others: Open Personal Agent]; Pydantic AI `SpendLimits` windows and a "report remaining budget" / wrap-up pattern [themes §4].
- A separate bucket for proactive work, which pauses first when limits are hit [duet].
- Receipts in a log, not in chat; per-call model/tokens/cost plus why each action was allowed [nod].
- An anomaly breaker (warn at 2.5× normal, halt at 5×) [themes §4].

### Security (added from the code review)
- Secret sentinels + allowed-hosts egress swap for sandbox scripts [openclaw §9.1.6]; iron-proxy as a ready-made equivalent [hermes §9.1.6].
- Vault values encrypted with associated data bound to their row; key-file checks; never create a new key over existing encrypted data [nod §12.2].
- Agent never writes memory; curator with verbatim-quote check [nod §12.9].
- Hardened sandbox flags and a validate step that refuses weaker settings; a security audit command [openclaw §9.1.1, §9.1.10].
- Sub-runs with a fixed denylist (never delegate, message, sign in, pay or schedule) [nod §12] [hermes §9].

### UX and tone
- Answer / question / stopped-because as the only valid endings [nod].
- "Dump it. Sort it. Get it done."; one review card per brain dump with Apply all; lead the brief with the first decision; a morning plan plus a Nightly Review; Focus Box; Overdue/Today/Later [saner].
- A brief that lists unavailable sources [duet: OpenDuet]; an honest note that check-ins can miss urgent items between runs [duet].
- Silent delegation, an explicit list of reasons to interrupt, no preamble [others: Poke].
- 3x/day digest slots; `disable_notification`; one message edited in place for long tasks [themes §3, §5] (⚠ `editMessageText` was not fetched).

---

## 4. What to avoid

- **Profiles that aren't boundaries**: Grok Bot's shared computer and account-wide connectors; Hermes's shared OS home; OpenClaw's cross-agent access on by default [grokbot] [hermes] [openclaw].
- **Memory leaks across tenants**: the Iris incident [others] 🏷.
- **Heartbeat churn and lost safeguards**: OpenClaw's migration removed duplicate suppression [openclaw].
- **Soft caps**: Lindy and Grok Bot caps that in-flight runs overrun [others] [grokbot].
- **Check-ins the user can't turn off** (Grok Bot needs support to disable them) [grokbot].
- **Approvals that never reach chat** [openclaw]; **acting without a gate** (Martin reports after the fact) [others] 🏷.
- **Policy as prose only** (OpenClaw standing orders) [openclaw] [themes §1].
- **Hub skills by default**: 13.4% critical issues [themes §2] 🏷 (Snyk).
- **Cheerleading copy** (Saner "amazing insights"), **cartoon personas** (Dots) [saner] [dots].
- **Silent constant reshuffling** (Motion) [others] 🏷 (Morgen).
- **One bot per profile** as forced by Hermes token locking [hermes]; heavy multi-tenant config surfaces [openclaw].
- **Closed hard dependencies and default telemetry** (OpenDuet needs CopilotKit Intelligence) [duet]; **heavy stacks** (GAIA's 5 databases, GTD AI's Keycloak + Meilisearch) [others].
- **[code]** Security settings that default to the insecure option (Hermes: egress proxy, Docker, write staging, skill scan all off by default). Plaintext secrets (OpenClaw). Approvals as a model-set boolean (OpenClaw Lobster). Learning loops fed untrusted transcripts and writing skills directly (Hermes). Gating shell syntax instead of effects (Hermes). Environment stripping by blocklist (Hermes).

---

## 5. Boundary options

### A. Agent/harness vs profile split

**Option 1: file workspace per profile + Postgres for runtime state.** Each profile is a folder or git repo (SOUL, USER, rules, skills, curated memory). Postgres holds tasks, runs, schedules, budgets and logs keyed by `profile_id`.
- *Used by:* OpenClaw (workspace vs state dir), Hermes (home per profile), Claude Code layering, OpenDuet package folder [openclaw] [hermes] [themes §1] [duet].
- *Pros:* human-editable, git diff serves as the audit log, skills stay portable (agentskills.io).
- *Cons:* RLS doesn't cover the files; agent writes need a commit flow; two sources of truth; Hermes-style duplication and drift between profiles.

**Option 2: everything in Postgres.** Persona, rules, memory blocks and skills (with versions) are rows, under RLS. Files are only export and backup.
- *Used by:* Letta (server DB, memory blocks), nod (Postgres + pg-boss, memory linked to its source message), Comma [themes §1] [nod] [others].
- *Pros:* one isolation mechanism (RLS) for everything, transactional, easy MCP exposure, queryable usage stats for a curator.
- *Cons:* harder to hand-edit or review; skill portability needs an export step; prompt editing needs tooling.

**Option 3: hybrid by author.** What the user writes (persona, hard rules, curated skills) lives in git. What Jess writes or changes often (memory, schedules, task state, draft skills, usage) lives in Postgres under RLS. Draft skills get promoted to git through approval.
- *Used by:* partly Claude Code (human CLAUDE.md vs agent auto memory), Hermes (files + `state.db`) [themes §1] [hermes].
- *Pros:* matches the trust split (human-written vs agent-written); makes the skill promotion gate natural.
- *Cons:* the most moving parts; rules are needed for which side every artifact lives on.

**Isolation strength** sits on top of any option: (i) a `profile_id` column + RLS; (ii) separate schemas, credential sets and connector grants; (iii) separate processes and bots (Hermes) [themes §1].

### B. Where the global concepts live (calendar, goals, check-ins, budget)

**Option X: mechanics in the harness, values in the profile, plus a "user core" layer.** The harness owns schemas and enforcement (calendar busy/free, goal rows, delivery slots and escalation, budget ledger). Profiles supply goals, slots, thresholds, allocations and tone. A core profile carries identity, time zone, hard rules and the master budget.
- *Precedent:* Claude Code layering; Anthropic harness goal JSON; Pydantic AI spend in code [themes §6].
- *Trade-off:* clear and enforceable, but needs inheritance and override rules.

**Option Y: global services.** Calendar, budget and check-in scheduling are single global services across profiles (one real calendar, one wallet, one inbox). Profiles only tag items.
- *Precedent:* Motion/Reclaim single calendar surface 🏷; Duet's single main thread and Tasks tab; Grok Bot account-wide connectors and weekly pool [themes §6] [duet] [grokbot].
- *Trade-off:* catches conflicts across profiles and keeps noise in one place, but weakens isolation (the Grok Bot failure mode).

**Option Z: fully per profile.** Each profile owns its calendar connector, cadence, budget and goals, as in a Hermes profile (its own cron, config and keys).
- *Precedent:* Hermes profiles, CowAgent agents, Carly custom agents [hermes] [others].
- *Trade-off:* strongest isolation, simplest RLS, but no view of work vs family clashes, and budget and interrupts are duplicated.

---

## 6. Open questions for the spec debate

1. Is a profile mainly soft context (tone, memory scope) or hard isolation (data, credentials, connectors)? Does family need the hard version?
2. Which isolation level for v0: an RLS column, separate credential sets, or separate processes?
3. Is there a "user core" layer that profiles inherit from, and can profiles override it or only add to it?
4. How is the active profile chosen: one bot with commands or topics, separate bots, or inference?
5. Where does profile content live: files, Postgres, or hybrid by author (Options 1–3)?
6. Calendar: a global busy/free service with writes scoped to the profile, or per-profile only?
7. Are goals a harness schema (rows with verification and a progress log) in v0, or later?
8. Check-ins: fixed digest slots (3x/day?), which item types break through quiet hours, and is the definition of "urgent" a fixed list or a score?
9. Budget: hard or soft caps; global, per profile or both; a separate proactive bucket; does Jess see its remaining budget?
10. Approvals: deterministic rules only, or rules plus a separate permission model (nod)? Do unanswered approvals expire, fall back to a default, or block?
11. Skills: who can create them (the user only, propose-and-approve, a draft tier)? Markdown only, or code tools too? Global or per profile, and can they be promoted across profiles?
12. Memory: only from the user's messages (nod)? Capped and consolidated (Hermes)? Shared "user facts" across profiles?
13. Scheduled jobs: can Jess create or modify its own jobs, under what guard, and is model choice pinned by the harness?
14. Is the GTD weekly review a harness ritual or a profile skill?
15. v0 scope: which of tasks, heartbeat, brief, approvals, budget ledger, skills, profiles and MCP are in the first batch?
16. Single inbox of open items across profiles, or one per profile?

The questions raised by the code review (checker that approves, agent memory writes, tainted reflection, per-run spend ceiling, and the rest) are listed and ranked in [code-critique.md](code-critique.md).

---

## 7. Research file index

- [code-critique.md](code-critique.md): **(14/12/26)** ranked critique of the Jess spec against the three codebases; disagreements and the call made on each.
- [hermes.md](hermes.md) (code-reviewed 15/12/26): Hermes Agent (Nous, MIT). Cron, heartbeat2, the skills/curator lifecycle, profiles as homes, approvals, budget-leash.
- [openclaw.md](openclaw.md) (code-reviewed 15/12/26): OpenClaw (MIT). Workspace vs state dir, bindings, heartbeat retired for automations, standing orders, goal tool, exec approvals.
- [nod.md](nod.md) (code-reviewed 15/12/26): nod by n8n (Apache-2.0). Closest stack to Jess; quiet schedules; tiered approvals with a separate permission model; strongest budget controls.
- [duet.md](duet.md): Claude Duet (closed) plus OpenDuet/OpenMuse (MIT). Brief and check-ins, cards with a recommendation, policy gateway, per-tenant package folder.
- [dots.md](dots.md): OpenAI dots (closed). Always-on agents, read-only idle research, allow/block/ask rules; pricing conflicts.
- [grokbot.md](grokbot.md): xAI Grok Bot (closed). Routines, offer-don't-do check-ins, six-part skills, shared computer that isn't a boundary.
- [saner.md](saner.md): Saner.ai (closed). ADHD-focused UX language, suggest-then-apply, brief and Nightly Review, GTD-lite tasks.
- [muse-town.md](muse-town.md): Meta Muse and Town (closed), brief. Goals/Feed UX, read/write split, credit metering.
- [others.md](others.md): short profiles: GTD AI, GAIA, Poke, CowAgent, Martin, Lindy, Carly, Motion, Lifestack, Open Personal Agent, Comma, Iris, Fambot.
- [themes.md](themes.md): cross-cutting themes: harness/profile boundary, skills research, interrupt research (Horvitz, PRISM, Fitz), budget (Pydantic AI), low-noise UX, global concepts table.
