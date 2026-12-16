# Jess research: cross-cutting themes

Scope: general web research on patterns across products and research, for Jess (a single-user assistant: VPS, Telegram, Postgres task engine with a deterministic heartbeat, Pydantic AI, internal and external workers). This file collects facts and options. It makes no spec decisions. Researched 2026-12-13.

Source notes:
- Hermes docs were read at `hermesagent.com/docs/...`. The search index also lists `hermes-agent.nousresearch.com/docs`. Both appear to serve the same docs.
- Vendor pages (Snyk, Morgen, Reclaim) promote their own products. Their claims are flagged as such.

---

## 1. Agent/harness vs profile/workspace boundary

### What products do

**Claude Code (CLAUDE.md, rules, skills, settings).** Source: https://code.claude.com/docs/en/memory
- Instructions are layered by scope: managed policy (org), user (`~/.claude/CLAUDE.md`), project (`./CLAUDE.md`), and local (`CLAUDE.local.md`, gitignored). They load in order from broadest to most specific.
- There are two kinds of memory. CLAUDE.md is written by the human and holds instructions. Auto memory is written by the agent and holds "learnings and patterns". Only the first 200 lines or 25KB of the agent's `MEMORY.md` is loaded.
- The docs say memory files are context, not enforced configuration: "To block an action regardless of what Claude decides, use a PreToolUse hook." This is a clear split. Prose goes in the profile. Enforcement goes in the harness.
- Placement guidance: "always do X" facts belong in CLAUDE.md. Multi-step procedures belong in skills. Path-specific guidance belongs in scoped rules, which load only when matching files are touched. The suggested size is under 200 lines per file.

**OpenClaw (workspace vs state dir).** Source: https://docs.openclaw.ai/concepts/agent-workspace/index.html
- The workspace (`~/.openclaw/workspace`) holds human-readable, git-backable profile content:
  - `AGENTS.md`: operating rules and memory rules
  - `SOUL.md`: persona and boundaries
  - `USER.md`: user preferences, capped at 4,000 chars
  - `IDENTITY.md`
  - `BOOT.md`
  - `memory/YYYY-MM-DD.md`: daily logs
  - `MEMORY.md`: curated, loaded only in the main private session
  - `skills/`: workspace skills, which take precedence over other skill locations
- The state dir (`~/.openclaw/`) holds config, credentials, a SQLite DB of sessions and transcripts, and managed skills. It must not be committed.
- `HEARTBEAT.md` and `TOOLS.md` are now listed as retired workspace files. The heartbeat seems to have moved out of profile prose.
- Profiles are selected by environment variable (`OPENCLAW_PROFILE`, which gives `~/.openclaw-<profile>/workspace`) or set per agent in config.
- The workspace "is a default working directory, not a hard sandbox."
- The docs recommend backing up the workspace to a private git repo, never secrets.

**Hermes Agent ("profiles", now called "agents").** Source: https://hermesagent.com/docs/user-guide/profiles
- Each agent has its own home directory. Isolated per agent: `config.yaml`, `.env` (keys), `SOUL.md`, memory, sessions, skills, cron jobs, state DB, and gateway state.
- Each agent runs its own gateway process and bot token. A token lock stops two gateways from using the same token.
- Cloning options: `--clone` copies config, keys, SOUL, skills and curated memory. `--clone-all` copies everything except session history and cron. Bot tokens are copied only with `--clone-channels`.
- Shared by default: logins with the default agent, and the real OS `HOME`, so external CLI credentials leak across agents unless `terminal.home_mode: profile` is set. The docs say plainly that agents are not sandboxes.

**Letta.** Source: https://www.letta.com/blog/agent-memory
- Core memory is a set of labeled, size-limited "memory blocks" pinned in context. The agent or other agents can edit them.
- Recall memory is searchable conversation history. Archival memory is indexed external knowledge, reached through tools.
- "Sleep-time" agents refine memory asynchronously while the main agent is idle.
- The agent's state lives in the server DB, not in prompt files.

**Agent Skills spec.** Source: https://agentskills.io/specification.md
- A skill is a portable directory: `SKILL.md`, plus optional `scripts/`, `references/` and `assets/`.
- Skills work across harnesses. A skill is profile content, and the harness supplies the loader.

**MCP.** Source: https://modelcontextprotocol.io/specification/latest.md
- Splits the host (the app), clients (connectors) and servers.
- Servers expose tools, resources and prompts. Clients can offer elicitation, which lets a server ask the user for input.
- Extensions include Tasks (async long-running work with durable handles and mid-flight input) and "Skills over MCP".
- Security principles: hosts must get explicit user consent before invoking tools. Tool descriptions and annotations count as untrusted unless the server is trusted.

**Anthropic long-running harness.** Source: https://anthropic.com/engineering/effective-harnesses-for-long-running-agents
- Puts goal state in the environment, not in the model's context: a JSON feature list with `passes` flags, a `claude-progress.txt` log, git commits, and `init.sh`.
- JSON was chosen over Markdown because "models are less likely to overwrite" it.

### Common shape across products
- **Harness (code):** loop, scheduler, tool runtime, permissions and hooks, model routing, budget enforcement, channel gateway, storage and DB.
- **Profile (data):** persona or SOUL, user facts, operating rules, skills, memory (curated plus logs), scheduled jobs, connector credentials, channel binding.
- Products disagree on where these live. Some keep them as files (OpenClaw, Claude Code) and some in a DB (Letta, Hermes state DB, OpenClaw sessions).
- Profile separation is mostly a separate home directory or DB with its own bot token. None of the products claims it is a security boundary.

### Options for Jess
- **A. File workspace per profile.** A git repo per profile (`work/`, `personal/`) holds SOUL, USER, rules, skills and curated memory. Postgres holds tasks, runs, logs and budgets, keyed by `profile_id`.
- **B. Everything in Postgres.** Profile content is stored as rows (memory blocks à la Letta, skills as rows with versions). Files are only exported for backup.
- **C. Hybrid.** Content the human writes is kept in git as files (persona, rules, skills). Content the agent writes, or that changes often, is kept in Postgres (memory, task state, schedules). Skills could be either.
- **Profile isolation strength:**
  - (i) a column (`profile_id`) only
  - (ii) separate schemas or DBs plus separate credential sets
  - (iii) separate processes or containers plus separate Telegram bots, as Hermes does
- **Enforcement stays in code,** following the CLAUDE.md "context, not config" point: approvals, budgets and tool allow-lists are code and DB policy, not prose.

### Open questions
- Does each profile get its own Telegram bot, or does one bot use topics or commands to switch profile? Hermes uses one bot per agent.
- What is shared across profiles: core identity of the user, calendar, budget pool, skills? Can a skill learned in "work" be promoted to "personal"?
- Are profiles mainly about context and tone (soft separation) or about data and credential isolation (hard separation)? Does a "family" profile with other people's data need hard isolation?
- Should agent-written memory be capped and pinned the way Claude Code (200 lines) and OpenClaw (`USER.md` at 4k chars) do it?

---

## 2. Skills systems and self-improvement loops

### Facts
**Agent Skills spec.** Source: https://agentskills.io/specification.md
- Required fields: `name` (≤64 chars, lowercase plus hyphens, must match the directory name) and `description` (≤1024 chars, says what the skill does and when to use it).
- Optional fields: `license`, `compatibility`, `metadata` (string map, which can carry a version or author) and `allowed-tools` (experimental pre-approved tools).
- Progressive disclosure happens in three levels:
  1. Metadata, about 100 tokens per skill, loaded at startup
  2. The body, recommended under 5,000 tokens or 500 lines, loaded when the skill is activated
  3. `scripts/`, `references/` and `assets/`, loaded on demand
- Validation: `skills-ref validate`.

**Hermes self-improvement.** Source: https://hermesagent.com/docs/user-guide/features/curator
- A background "self-improvement review fork" runs about every 10 turns and can create skills, tagged as agent-created.
- The foreground agent can also create skills through `skill_manage(action="create")` or `/learn`. These are tagged `created_by: learn`.
- `.usage.json` tracks views, uses and patches for each skill.
- The curator runs on idle, not on a cron schedule. Defaults: 7 days since the last run and 2 hours idle.
  - Phase 1 (deterministic): stale after 14 days, archived after 30. The page also says 30 and 90 in another place, so it is inconsistent. Archived skills are recoverable.
  - Phase 2 (optional): an LLM pass keeps, patches, merges or archives skills.
- Pinned skills are never auto-archived. Skills referenced by cron jobs are protected. Locked skills cannot be changed by the agent.
- Other safeguards: tar.gz snapshots, rollback, a per-mutation audit ledger, and an optional `skills.write_approval` gate.
- The curator page describes no content scanning.

**Voyager.** Source: https://arxiv.org/abs/2305.16291
- Three parts:
  - An automatic curriculum
  - A skill library of executable code
  - Iterative prompting using environment feedback, execution errors and self-verification
- The skill library carried over to new worlds. The core loop is: write the skill as code, verify it, then store it.

**SkillsBench.** Source: https://arxiv.org/html/2602.12670v1
- Curated skills raised pass rate by 16.2pp on average, but 16 of 84 tasks got worse.
- Self-generated skills did not help on average (about -1.3pp).
- 2–3 focused skills (+18.6pp) beat 4 or more (+5.9pp). "Comprehensive" skills hurt (-2.9pp).
- With skills, a small model beat a larger model without them.
- The paper has some internal inconsistencies in its numbers.

**Safety of imported skills.** Source: https://snyk.io/blog/toxicskills-malicious-ai-agent-skills-clawhub/ (vendor report)
- Of 3,984 ClawHub and skills.sh skills, 13.4% had a critical issue and 76 were confirmed malicious. 91% of those malicious skills also used prompt injection.
- Attacks seen: downloading external binaries, obfuscated exfiltration, and disabling security.
- Recommendations: scan skills, rotate credentials, and check `SOUL.md` and `MEMORY.md` for unauthorized edits. Memory files are an attack surface too.
- See also Unit42: https://unit42.paloaltonetworks.com/openclaw-ai-supply-chain-risk/ and arXiv 2605.28588: https://arxiv.org/html/2605.28588

### Patterns observed
- Who creates skills: the human only, the agent on request (`/learn`), or the agent autonomously in a background review.
- Lifecycle signals: usage counts, staleness, pin and lock, and protection when a schedule references the skill.
- Verification before a skill is stored: Voyager self-verifies. Hermes snapshots and audits, with optional write approval.
- Research suggests self-written skills are unreliable unless they are verified (SkillsBench). That argues for evals or a review gate.

### Options for Jess
- **Creation modes:** (a) the user only, (b) Jess proposes a skill and the user approves it in Telegram, (c) Jess writes skills freely to a "draft" tier and promotes them to "active" after N successful uses or a passing eval.
- **Skill format:** follow the Agent Skills spec for portability, and put Jess-specific fields in `metadata` (version, created_by, profile scope, eval refs).
- **Store skills in git,** so the diff is the audit log. Jess opens "skill change" commits and the user reviews them like a PR, or they auto-merge for the draft tier.
- **Evals for each skill:** a few input/expected-outcome cases. Run them when the skill changes, and periodically from the heartbeat. Track trigger accuracy (whether the skill was picked when it should be) separately from task success.
- **Curator as a deterministic heartbeat job:** compute staleness from the usage table. Run LLM consolidation only on demand.
- **Imported skills:** none by default. Or scan, read and pin a specific version, then strip or deny `allowed-tools`.
- **Write-protect `SOUL`, `USER` and rules** from agent edits, or route those edits through approval.

### Open questions
- Should "skills" also include code tools (Python functions for the internal workers), or only Markdown procedures? Voyager's skills are code.
- How far can Jess change itself: skills only, or memory, schedules and its own prompts too?
- How does Jess measure whether a skill helped? Possible signals: run outcome, the user's feedback, eval.
- How do skills relate to profiles: global skills plus per-profile overrides, as in OpenClaw where workspace skills win?

---

## 3. Check-in, interrupt and human-in-the-loop patterns

### Facts
**LangChain ambient agents.** Source: https://www.langchain.com/blog/introducing-ambient-agents
- Ambient agents "listen to an event stream and act on it accordingly". They are not necessarily fully autonomous.
- Three human-in-the-loop modes:
  - **Notify:** flag an event without acting.
  - **Question:** ask for missing info instead of guessing.
  - **Review:** approve, edit or give feedback on a proposed action.
- **Agent Inbox:** an email- or ticket-style UI for all open items. They built it because Slack notifications were easy to lose.
- Human feedback feeds the agent's long-term memory.

**Horvitz, Principles of Mixed-Initiative UIs (CHI '99).** Source: https://www.erichorvitz.com/chi99horvitz.pdf
- 12 factors, including:
  - consider uncertainty about the user's goals
  - time services to the user's attention
  - weigh costs and benefits
  - use dialog to resolve uncertainty "without pestering"
  - make it cheap to invoke or cancel
  - do less but do it correctly
  - keep learning
- Expected-utility thresholds: below p*, do nothing. Between the thresholds, ask (dialog). Above, act. When the user is focused, the threshold rises.
- Deferral: LookOut delays service until the user is likely ready.

**PRISM (2026).** Source: https://arxiv.org/html/2602.01532v1
- Intervene only if p_accept ≥ τ(p_need) = C_FA / (C_FA + p_need·C_FN). C_FA is the cost of a false alarm. C_FN is the cost of a miss.
- On ProactiveBench, the false-alarm rate fell from about 50% to about 23%.
- Calibration matters: the dynamic threshold underperformed when p_need was miscalibrated.
- Related benchmarks: ProactiveBench (https://arxiv.org/html/2410.12361v3) and ProAgentBench (https://arxiv.org/html/2602.04482v1).

**Interruption cost (Mark, Gudith, Klocke, CHI '08).** Source: https://www.ics.uci.edu/~gmark/chi08-mark.pdf
- Interrupted people finished as fast or faster. They paid with significantly higher stress, frustration, time pressure and effort.
- Different-topic interruptions raised workload most.
- Lab study, n=48.
- The popular "23 minutes to recover" figure is not from this paper.

**Notification batching (Fitz et al. 2019).** Source: https://communities.springernature.com/posts/batching-notifications-can-improve-attention-well-being-and-productivity (also https://scholars.duke.edu/display/pub1402953)
- Notifications batched 3x/day (9am, 3pm, 9pm) improved attention, mood, productivity and stress, and reduced phone unlocks.
- Hourly batching gave few benefits.
- No alerts at all increased anxiety.

**Hermes cron silence.** Source: https://hermesagent.com/docs/user-guide/features/cron
- If a scheduled run returns `[SILENT]`, nothing is sent, but the output is saved.
- Failed runs always deliver.
- Script-only jobs with empty stdout are silent.

### Patterns observed
- Classify every outbound item: FYI, question, approval needed, or failure. Each type gets different urgency and channel treatment.
- Urgent items go out immediately. Everything else waits for a digest at fixed times, a few per day, not hourly.
- "No news is silent" is the default for scheduled jobs. Failures always break through.
- An inbox or queue of open items needing input, separate from the chat stream.
- Thresholds depend on context: higher bars during focus time or quiet hours, and an explicit cost for false alarms.

### Options for Jess
- Map Telegram to the modes:
  - **Notify:** a silent message (`disable_notification`), or folded into a digest.
  - **Question:** a message with an inline keyboard of quick answers.
  - **Review:** a draft plus Approve / Edit / Reject buttons.
  - **Urgent:** a normal message that makes sound.
  - Telegram params: https://core.telegram.org/bots/api/methods/sendmessage.md
- **Digest cadence:** fixed slots, for example morning, midday and evening, roughly the 3x/day Fitz pattern. Some items carry an "urgent" override.
- **Open-items inbox:** a Postgres view of pending questions and approvals. A `/inbox` command or a pinned, edited summary message shows it.
- **When blocked**, a delegated task can (a) park and add to the inbox, (b) take a reversible default and report it, or (c) escalate at once. The choice could depend on deadline and reversibility.
- **Escalation ladder:** item in digest → silent message → audible message → repeat after N hours. Optionally, quiet hours that only certain types can break.
- **Feedback capture:** "less of this" or "more of this" buttons on proactive messages, stored as per-type thresholds. These are learned over time, in Horvitz's sense.

### Open questions
- What counts as "urgent" enough to wake the user? Is it a fixed list (calendar conflict within 1h, payment failure, security) or a scored decision?
- Does Jess know the user's state (focus time, sleep, meetings) from their calendar, and does that raise thresholds?
- Should unanswered questions expire, fall back to a default, or block the task?
- One inbox across profiles, or one per profile?

---

## 4. Budget and cost control

### Facts
**Pydantic AI.** Source: https://pydantic.dev/docs/ai/harness/spend/ and https://pydantic.dev/docs/ai/api/usage/
- `UsageLimits` caps requests, tokens (input, output, total, including per request) and cost for one run. It does not handle time windows or counters shared across workers.
- A `SpendLimits`/`Budget` layer adds `usd` caps with windows `run`, `conversation`, `day` (the default), `month` and `total`.
- Prices come from the `genai-prices` registry, or from a custom price function.
- `Spent` tracks usd, tokens, requests and unpriced requests.
- `SpendLimitExceeded` is raised on the next request after a window is spent. The request that crosses the line still completes.
- "Report remaining budget" can show the model `remaining_usd`. There is also a "wrap up at limits" pattern: https://pydantic.dev/docs/ai/harness/wrap-up-at-limits/

**Cost circuit breaker example.** Source: https://dev.to/sebastian_chedal/the-cost-circuit-breaker-how-we-prevent-runaway-spending-across-9-ai-agents-4i5k
- A monitor runs every 30 minutes. It warns at $50/day (2.5× normal spend) and halts at $100/day (5× normal), with a separate monthly warning.
- On a trip it alerts a human and pauses jobs, while essentials keep running on a cheaper tier.
- Anti-loop rule: at most 3 retries per item per day, with a 2-hour gap.
- Each job's model is pinned in config.
- Other write-ups: https://dev.to/amih/a-litellm-circuit-breaker-that-kills-runaway-agent-runs-3fp6 and https://forum.langchain.com/t/how-are-you-handling-runaway-agent-costs/3913.md

**Hermes.**
- Cron jobs follow a model resolution chain: per-job pin → `cron.model` → main model. The agent cannot repoint a job's model. Reasoning effort can be set per job. Source: https://hermesagent.com/docs/user-guide/features/cron
- Script-only cron (`no_agent`) uses zero tokens.
- Provider routing can optimize for cost, speed or quality: https://hermesagent.com/docs/user-guide/features/provider-routing

**Skills can replace model size.** SkillsBench found Haiku with skills beat Opus without them. That is an indirect cost lever. Source: https://arxiv.org/html/2602.12670v1

### Patterns observed
- Layered caps: per request → per run or task → per day → per month, plus anomaly detection relative to normal spend.
- Deterministic work never calls an LLM. Scripts and SQL handle polling, diffing and threshold checks. The LLM is called only when something changed.
- Model tiering: a cheap model for triage, classification and digests. A strong model for planning and hard tasks. The model is pinned per job, and the agent cannot upgrade itself.
- Show the model its remaining budget so it can wrap up cleanly instead of being cut off.
- Breaker behavior varies: alert-only, pause the offending job, or downgrade the model.

### Options for Jess
- Keep a budget ledger in Postgres: one row per model call with task_id, profile_id, worker, model, tokens and usd. Daily and monthly views feed the digest.
- **Caps at task, day and profile level.** For example, each task carries a `max_usd`. The heartbeat checks the daily total against soft and hard limits.
- **When a cap is hit:** finish the current step → park the task with status `budget_blocked` → put an "approve $X more?" button in the inbox.
- **Heartbeat checks without LLM calls.** The heartbeat runs SQL and scripts first and wakes a model only on a real trigger.
- **Model routing table** in harness config (per task type), not chosen by the agent.
- **External workers** (other agents or services) report their own cost, or get a fixed per-call estimate.

### Open questions
- Is the budget global, per profile, or both? Should family usage count against the user's budget?
- Hard stop or soft warning when the daily cap is hit while an interactive conversation is running?
- How should subscription-based external workers (fixed cost) be counted against per-token API spend?
- Does Jess get to see and reason about its own budget (Pydantic AI's remaining-budget pattern), or is the budget enforced invisibly?

---

## 5. Low-noise UX

### Facts
- **Calm technology** (Weiser/Brown; popularized by Amber Case). Principles: technology should need the smallest possible amount of attention, should inform without demanding focus, should use the periphery, and should work even when it fails. Sources: https://oreilly.com/content/principles-calm-technology-we-are-not-bad-at-technology-technology-is-bad-at-us and a checklist at https://fastcompany.com/90177398/are-you-respecting-users-time-a-calm-technology-checklist (from search results; not fetched in full).
- **Horvitz:** use "courteous" defaults, make it cheap to cancel, and scale the precision of service to uncertainty. Source: https://www.erichorvitz.com/chi99horvitz.pdf
- **Fitz:** fixed, infrequent batches beat both constant alerts and no alerts. Source: https://communities.springernature.com/posts/batching-notifications-can-improve-attention-well-being-and-productivity
- **LangChain:** chat streams lose track of open items, so they added a separate inbox. Source: https://www.langchain.com/blog/introducing-ambient-agents
- **Hermes:** `[SILENT]` marker. The default header and footer on cron output can be turned off. Source: https://hermesagent.com/docs/user-guide/features/cron
- **Telegram tools for quiet delivery:** `disable_notification` (no sound), inline keyboards (one-tap answers), `link_preview_options` (suppress previews), and reply threading. Source: https://core.telegram.org/bots/api/methods/sendmessage.md. Editing an existing message in place (the `editMessageText` method in the Bot API) lets a status message update without new alerts. This is a well-known API feature and was not fetched for this file.
- **Motion vs Reclaim** (competitor-written comparison): users complain that Motion's "constant reshuffling can feel overwhelming". Too much automation is a form of noise. Source: https://www.morgen.so/blog-posts/motion-vs-reclaim

### Patterns observed
- Silence is the default. Report exceptions and decisions, not activity.
- One message per subject, edited in place as status changes, instead of streaming new messages.
- Terse copy: lead with the decision or ask, keep detail behind a "more" button or command.
- Fixed delivery times, so the user knows when to look.
- Stable plans: don't reshuffle the calendar or task list without explaining why.

### Options for Jess
- **Message types and their sound:**
  - digest (scheduled, silent or audible by slot)
  - ask (inline buttons)
  - alert (audible)
  - receipt (silent, or no message at all; logged only)
- **"Living" status messages:** a long-running delegated task gets one message that is edited in place. It is finalized with an outcome line.
- **Copy rules as harness templates:** first line = what the user needs to know or do, at most N lines, details on request (`/why`, `/log <task>`).
- **Do-not-disturb states:** quiet hours, focus (taken from calendar events), and an explicit `/dnd 2h`. Only items above a threshold break through.
- **Weekly "noise review":** count of messages by type, response rate, and ignored messages, to tune thresholds.

### Open questions
- Should receipts for completed delegated tasks be sent at all, or only shown in the digest?
- How terse is too terse? The user's preferred tone and length per profile, which is profile content.
- Should Telegram's pinned message serve as an always-current dashboard (today's agenda, open asks, budget)?

---

## 6. Global concepts: harness or profile content?

The cases for and against each concept, drawn from the patterns above.

| Concept | Case for the harness (code, global) | Case for the profile (content, per profile) | Precedent |
|---|---|---|---|
| **Time / calendar** | Time zone, clock, quiet hours and "is the user busy now" are needed by the scheduler, interrupt logic and budget windows. The user has one real calendar, so conflicts are global. | Work and personal calendars differ. A family profile may have a shared calendar. Each profile could have its own connector. | Reclaim/Motion treat the calendar as the single scheduling surface (https://www.morgen.so/blog-posts/motion-vs-reclaim). Hermes cron is a per-agent feature (https://hermesagent.com/docs/user-guide/features/cron). |
| **Goals / OKRs** | A goal schema (goal → project → task, status, verification, progress log) is engine logic. Anthropic's harness keeps goal state in structured JSON the agent can only flip, not rewrite. | The actual goals are personal content and differ by profile. | https://anthropic.com/engineering/effective-harnesses-for-long-running-agents |
| **Check-in cadence** | Delivery slots, escalation ladder, silent and failure rules, and DND are mechanics the heartbeat must enforce deterministically. | Preferred times, tone, thresholds and which item types are urgent vary by profile (work hours vs evenings). | Hermes `[SILENT]` / failure rules are in the harness. LangChain notify/question/review are framework concepts. |
| **Budget** | Enforcement must be in code (Pydantic AI limits, breakers). The money is the user's, one pool. | Per-profile allocations ("family ≤ $X/month"). | https://pydantic.dev/docs/ai/harness/spend/ |
| **Identity / persona** | One "Jess" identity and safety rules everywhere. Hard rules belong in hooks or policy, not prose. | Tone and context differ by profile. Hermes and OpenClaw each keep a SOUL per agent or workspace. | https://hermesagent.com/docs/user-guide/profiles, https://docs.openclaw.ai/concepts/agent-workspace/index.html, https://code.claude.com/docs/en/memory |
| **Memory** | Memory mechanics (write, cap, consolidate, search) are engine logic. Some facts about the user apply to every profile. | Contents are scoped. Work memory should not leak into family. OpenClaw loads `MEMORY.md` only in the main private session. | Letta blocks (https://www.letta.com/blog/agent-memory), Claude Code auto memory caps |
| **Skills** | Loader, lifecycle, evals and safety are engine logic. | Skill contents are content. Some are profile-specific. | https://agentskills.io/specification.md, https://hermesagent.com/docs/user-guide/features/curator |
| **Tasks / GTD** | Task states (inbox, next, waiting, someday, done), the heartbeat and delegation are core engine logic in Jess's design. | Lists, contexts and projects are content. A project belongs to one profile. | (no single source; follows from Jess's Postgres task engine) |

### Options for Jess
- **"Mechanics in harness, values in profile":**
  - The harness defines the schemas and enforcement for time, goals, cadence, budget, memory, skills and tasks.
  - Each profile supplies values: goals, preferred slots, thresholds, allocations, persona, memory contents.
  - A small "global profile" (user core: identity, time zone, hard rules, the master budget) sits above work, personal and family. This mirrors the Claude Code user → project layering.
- **Calendar as a global service:** read all calendars to detect busy/free and conflicts. Writes go to the active profile's calendar only.
- **Goals as structured rows,** with verification criteria and a progress log, following the Anthropic harness pattern. The agent can update status and log progress but not silently rewrite the goal.

### Open questions
- Is there one "user core" profile that every other profile inherits from? Can a profile override inherited values, or only add to them?
- What happens when profiles collide, for example a work task and a family event at the same time? Which profile's rules win when Jess decides to interrupt?
- Should the family profile be operated by family members (other Telegram users)? That brings in multi-user concerns the brief says to avoid.
- How does Jess pick the active profile for a message: explicit command, separate bot, or inference?
- Does GTD "weekly review" belong as a harness ritual (a fixed heartbeat job) or as a skill in the profile?
