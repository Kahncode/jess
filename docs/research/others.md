# Jess competitor research: other products (short profiles)

Researched 2026-12-13. Facts and options only, no spec decisions. Several sources are vendor or competitor blogs (eesel, Morgen, Makerstack); those are flagged where it matters. "n/d" means the source didn't document it.

## Comparison table

| Product | OSS? | Price | Maturity | Loop / scheduling | Check-in / approval | Budget controls | Tasks / calendar | Most relevant to Jess |
|---|---|---|---|---|---|---|---|---|
| GTD AI | AGPL-3.0 | Self-host only | Very early (73 commits, 1 star) | No agent. Rust task service plus MCP adapter | n/d (relies on undo and audit history) | None needed, since it uses no model key | Full GTD model; no calendar | Task data model, agent notes, undo |
| GAIA | PolyForm Noncommercial | $30/mo cloud, or free to self-host | Active (3.3k commits, 327 stars) | Comms agent, executor agent, per-integration subagents; cron and event workflows | Autonomy low/med/high; categories that skip approval; drafts never sent | n/d | Todos, calendar, meeting briefs | Delegation split, quiet hours, audit log |
| Poke | Closed | Free, $19, $199/mo | Scaled (100M+ msgs/3 mo); joined Cognition | Interaction agent plus parallel execution agents; email and cron triggers | Draft, display, approve; emoji reactions count as yes/no | Tiered credits | Email, calendar, reminders | Silent delegation, tone rules, wait tool |
| CowAgent | MIT | Free | Very popular (47.6k stars) | Agent core, scheduler tool, self-evolution | Session permission modes | Prompt caching, /compact | Scheduler only | Skill creator, "Deep Dream" memory |
| Martin | Closed | $21–49/mo | YC S23, since 2024 | Background tasks (Basic allows 2 at a time) | Logs after the fact; no approve-before-send | n/d | Email, calendar, to-dos, wake-up calls | Wake-up calls, briefing |
| Lindy | Closed | Credits, about $30–50/seat | Since 2023 | Agent builder, scheduled jobs | Per-action rule: require approval, auto-allow, or hide; dry-runs | Per-teammate credit caps (soft) | Daily brief, calendar | Per-action approval matrix, dry-run |
| Carly | Closed | Free / $35/mo | Launched 2025 | Triggers (email, calendar, forms) | n/d | Credits | Scheduling by CC, task manager | Separate agents, each with its own identity |
| Motion | Closed | $29–69/mo | Mature SaaS | Auto-scheduler that reshuffles continuously | n/a | AI credits; scheduling uses none | Auto time-blocking | Deterministic scheduling separate from LLM |
| Lifestack | Closed | $50/yr | YC, small | Energy-curve planner | Suggestions | n/a | Wearable-driven time-blocking | Plans that react to energy and sleep |
| Open Personal Agent | Apache-2.0 | Cloudflare $5/mo plus model costs | Skeleton, "not ready" | Durable Object, Workflows, cron | n/d | **$5/day per-user cap; worst-case reservation per call** | n/d | Budget reservation pattern |
| Comma (new) | AGPL-3.0 | Hosted or self-host | Early but serious | Persistent Tasks; agent-written "Loops" wake the model | **Needs Review** task state | n/d | Task-centric | Closest match to Jess's task engine plus heartbeat |
| Iris (new) | Closed (runs on Hermes) | Free / $15–19/mo | Launched Sep 2026 | Hermes, with native cron and memory turned off | Preview before consequential actions | n/d | Gmail read-only, calendar | Hosted Hermes; memory-leak incident |
| Fambot and family apps (new) | Closed | Free in beta | Pre-seed | Nightly summary | n/d | n/a | Family checklist | Family profile ideas |

---

## GTD AI (github.com/ChrisDelvalle/gtd-ai)

**What it is:** A self-hosted task system for people and AI assistants. It combines David Allen's GTD with an urgency/importance matrix. You describe work in chat, and the assistant turns it into next actions, projects, deadlines, dependencies and work blocks. ([repo](https://github.com/ChrisDelvalle/gtd-ai))

- **License, pricing, maturity:** AGPL-3.0-only, self-hosted, no hosted option or price. 73 commits, 1 star, no releases. It's a one-person, very early project.
- **Architecture:** Not an agent. It's a task backend that agents drive:
  - A React web UI, a Rust service (tasks, projects, scheduling, change history) and a Node.js MCP adapter.
  - Postgres with row-level security, Meilisearch as a rebuildable index, Keycloak for auth, Caddy, Docker Compose.
  - Assistants "go through the same business rules" as the web UI.
  - Channels are the web UI, MCP clients, and interactive cards in ChatGPT and Claude.
- **GTD model:**
  - Inbox, then clarify into next actions.
  - Projects show next-action and blocked counts. Someday is kept apart from commitments.
  - Deadlines and "start by" dates; estimates plus a buffer; effort.
  - Waiting and blocked states. Tasks **inherit priority from the work they block**.
  - Recommendations weigh importance, timing and dependencies, and re-rank as deadlines near and blockers clear.
  - No contexts or energy fields documented. No named weekly review; date-filtered history is suggested as material for a weekly recap.
- **Agent notes:** Working context (decisions, progress, open questions) lives separately from user-facing descriptions, so a new chat can resume the work without cluttering the task.
- **Safety:** Audit history, undo, version checks, retry-safe batches.
- **Calendar:** None built in.
- **Not documented:** check-ins, approvals, budget (it needs no model key).
- **Borrow:** priority inheritance from blocked work; agent notes kept apart from task text; undo and version checks on every agent mutation; retry-safe batches; a rebuildable search index.
- **Avoid:** Keycloak plus Meilisearch is a heavy stack for a single user.
- **Open questions:** whether the MCP tool list is worth reading in source; how well the recommendation algorithm works in practice.

## GAIA (github.com/theexperiencecompany/gaia)

**What it is:** An open-source proactive assistant. It triages Gmail every morning, drafts replies but never sends them, and briefs you before meetings. ([repo](https://github.com/theexperiencecompany/gaia))

- **License and pricing:** PolyForm Noncommercial 1.0.0, which is source-available rather than OSI open source. Cloud Pro is $30/mo. Self-hosting is free for personal use; bring-your-own keys and models are self-host only.
- **Maturity:** 3,367 commits, 327 stars, 70 open PRs. Very active.
- **Stack:**
  - Nx monorepo: Next.js web, Electron and React Native apps (both beta).
  - FastAPI plus LangGraph backend; LiveKit voice.
  - Postgres, Mongo, Redis, ChromaDB, RabbitMQ.
  - Bots for iMessage, WhatsApp, Telegram, Slack and Discord, all tied to one account with shared memory.
- **Agent loop:** Three tiers:
  - A **comms agent** talks to you and can only delegate.
  - An **executor** does the work in the background (shell, files, research, todos).
  - **Per-integration subagents** run in parallel, each scoped to its own tools.
- **Scheduling:** Plain-English workflows run on cron or on events: email, calendar change, Slack, GitHub, Linear, Notion, Sheets. Composio supplies 100+ apps.
- **Memory:** A mem0 knowledge graph of people, projects and preferences that you can view, edit and delete. It also stores **reusable procedures, including what worked and known gotchas** (a form of self-improving skills).
- **Skills:** Uses the Agent Skills spec; skills can be installed from GitHub. Any MCP server can be added, and there's a marketplace.
- **Check-in UX** ([proactive docs](https://www.mintlify.com/theexperiencecompany/gaia/concepts/proactive-ai)):
  - Background runs use a "silent mode."
  - Notifications are tiered: in-app, daily email digest, desktop for important items, push for urgent ones.
  - Batching, focus hours and quiet hours apply.
  - Autonomy setting (low/med/high) plus categories that skip approval. The docs advise starting supervised.
  - Proactivity can be paused, and there's an audit log of autonomous actions.
- **Budget:** Not documented.
- **Tasks and calendar:** Todos; it replans the afternoon when a meeting is cancelled; meeting briefs with attendee research; reminders 10 minutes out with join links. Goals are not documented in current docs.
- **Borrow:** a comms agent that can only delegate (close to Jess's internal vs external workers); procedural memory with "gotchas"; tiered notification urgency; quiet hours; an autonomy dial plus category allowlist; an audit log.
- **Avoid:** the sprawling multi-database stack; multi-channel breadth Jess doesn't need.
- **Open questions:** how it decides silent vs notify (not specified); whether goals exist in the current version.

## Poke (The Interaction Company of California)

**What it is:** A text-first proactive assistant. There's no app; you message it. Channels are iMessage (via Linq, and the first agent approved for Apple Messages for Business), SMS, Telegram, and WhatsApp in some markets. ([TechCrunch](https://techcrunch.com/2026/04/08/poke-makes-ai-agents-as-easy-as-sending-a-text/), [AppleInsider](https://appleinsider.com/articles/26/06/04/first-ai-agent-for-messages-business-chat-approved-by-apple))

- **License and pricing:** Closed, cloud-only. Free ($0, email and calendar), Pro $19/mo, Ultra $199/mo (frontier models every session, pay-as-you-go beyond credits, "Poke Human" included). In beta, users negotiated price with the bot ("Bouncer mode"). ([rywalker](https://rywalker.com/research/poke), [OpenPoke post](https://composio.dev/content/open-poke))
- **Maturity:** $25M raised at a $300M post-money valuation. 100M+ messages in three months. Cognition took the company in on July 23, 2026.
- **Architecture,** per a leaked system prompt ([mirror](https://www.mintlify.com/x1xhlol/system-prompts-and-models-of-ai-tools/commercial/poke)):
  - One **personality / interaction agent** presents as a single entity and never exposes internals.
  - **Execution agents** have no user access. They run in parallel and report back.
  - Input is tagged by type: user message (top priority), agent report, triggered automation, incoming email, system update, periodic reminder, conversation summary, and a memory/context block.
- **Triggers:** Email triggers and cron triggers, presented to the user as "automations" or "reminders." Setup asks whether you want a notification each time.
- **Recipes:** Shareable, installable automations; creators earn $0.10–1 per signup.
- **Integrations:** Gmail, Outlook, Calendar, Notion, Linear, GitHub, health devices, Hue and Sonos, custom MCP.
- **Model routing:** The model is picked per task.
- **Check-in UX:**
  - By default it **does not message you when it delegates**.
  - It speaks up for immediate status, a draft ready for review, a confirmation needed, or an agent needing input.
  - A **wait tool** silently drops mis-fired triggers and low-value agent updates.
  - Emails and calendar changes go through a draft-display-approve flow. **Emoji reactions count as yes or no.**
- **Tone rules:** Witty and warm, never sycophantic. No preamble or stock closers. Match the user's length, casing and emoji use. "Friend, not corporate support."
- **Budget:** Tiered credits. Every-email automations cost real-time inference, which drives the pricing.
- **Borrow:** silent delegation by default; an explicit list of interrupt reasons; the wait/no-op tool; typed inbound events; draft-then-approve with reactions as approvals (Telegram supports reactions); "automations" wording; strict brevity rules.
- **Avoid:** an opaque, unpredictable credit model.
- **Open questions:** how it handles memory; what changes under Cognition.

## CowAgent (github.com/zhayujie/CowAgent)

**What it is:** An MIT-licensed "super AI assistant and agent harness" (formerly chatgpt-on-wechat). 47.6k stars, v2.2.1 released 2026-10-14, frequent releases. ([repo](https://github.com/zhayujie/CowAgent))

- **Channels:** Web console, Telegram, Slack, Discord, and many Chinese platforms.
- **Agent core:** Plans, decomposes tasks and loops over tools until the goal is reached. A built-in `scheduler` tool handles scheduled tasks.
- **Memory:** Three tiers (context, then daily, then long-term `MEMORY.md`). A nightly **"Deep Dream"** pass distills memory. Retrieval is hybrid keyword plus vector. There's also a curated Markdown knowledge wiki with a graph view.
- **Skills:**
  - Installed from Skill Hub, GitHub, ClawHub or a URL.
  - A `skill-creator` builds skills through conversation.
  - **Self-Evolution** reviews conversations to improve skills, follow up on unfinished tasks and consolidate memory.
- **Multi-agent teams:** Each agent has its own memory, knowledge and workspace, which could map to profiles.
- **Sandbox:** None; it warns to run only in trusted environments. Session-level permission modes exist.
- **Cost:** Warns that agent mode uses far more tokens. Prompt caching, `/compact`, fallback models.
- **Borrow:** a nightly consolidation job (fits a deterministic heartbeat); a self-evolution review pass; agents with separate workspaces as a profile model.
- **Avoid:** no sandbox; channel sprawl.

## Martin (trymartin.com)

**What it is:** A YC S23 assistant you text or call. Channels are phone, SMS, WhatsApp, email, Slack, iOS and web. ([eesel review](https://www.eesel.ai/blog/martin-ai-review); eesel is a competitor)

- **Pricing:** Basic $21/mo yearly or $35 monthly, limited to **two background tasks at a time**. Pro $30/$49 adds unlimited proactive actions. 7-day trial only.
- **Features:** Up to 5 Gmail and 5 Outlook accounts; calendars (Google, iCloud, Outlook); reminders and to-dos; daily email digest; briefings; **wake-up calls**; "cc to schedule." It texts contacts from its own number.
- **Check-in:** It reports actions after the fact; no approve-before-send setting is documented. Founders admitted reliability issues on complex actions (2024).
- **Borrow:** wake-up calls and voice escalation for truly urgent items; capping concurrent background tasks as a cost lever.
- **Avoid:** acting without an approval gate; thin privacy documentation.

## Lindy (lindy.ai)

**What it is:** A hosted AI teammate and personal assistant for Slack, email and calendar, also reachable by iMessage or SMS. Founded by Flo Crivello in 2023. ([rywalker](https://rywalker.com/research/lindy))

- **Pricing:** Credits. Team is $29.99–49.99 per seat (public pages conflict). Top-ups are $10 per 1k credits. A lookup costs 2–250 credits; deep research 250–1,000.
- **Architecture:** Agent builder, Autopilot computer use, 3,000+ integrations, model choice per task, scheduled jobs. An MCP endpoint lets Claude or Codex start Lindy jobs.
- **Approvals:** **Each integration's write actions can be set to require approval, allow automatically, or hide.** Recurring reports show a draft first. **Scheduled routines can be dry-run.**
- **Budget:** Per-teammate credit caps, but in-progress tasks can overrun them. Work pauses when credits run out.
- **Borrow:** a per-tool, per-action approval matrix (require, auto, hidden); a dry-run mode for new scheduled jobs; pausing when budget runs out.
- **Avoid:** soft caps that running tasks can overrun; unpredictable per-task cost.

## Carly (usecarly.com)

**What it is:** An AI executive assistant for scheduling over email and SMS, email triage, CRM, and calls. ([site](https://www.usecarly.com/index.md))

- **Pricing:** Free (inside ChatGPT, Claude or MCP apps; task manager; multi-calendar view). Personal $35/mo with credits. Org $35/seat adds phone numbers and a receptionist.
- **Features:**
  - CC Carly to schedule a meeting.
  - Hourly triage that flags important email.
  - Memory of contacts and preferences.
  - **Custom agents, each with its own name, email address, integrations, permissions and files**; SOPs taught as skills.
  - Triggers on email, calendar or form events.
- **Not documented:** approval modes, tone.
- **Borrow:** "CC the assistant" as an intake channel; separate agents, each with its own identity and permissions (a possible model for work vs personal profiles).
- **Avoid:** business-receptionist scope.

## Motion (usemotion.com)

**What it is:** An AI calendar, task and project tool that auto-schedules tasks into the calendar and reshuffles them in real time. ([Morgen review](https://www.morgen.so/blog-posts/motion-review); Morgen is a competitor)

- **Pricing:** Pro AI $29–49/mo, Business AI $39–69/mo, with 7.5k–15k AI credits. **Auto-scheduling and task creation use no credits**; chat, notetaker and docs do.
- **Behaviour:**
  - Priority-based slotting.
  - Unfinished tasks roll forward.
  - When a meeting overruns, tasks shift.
  - Dependencies and Gantt charts.
- **Weaknesses:** Rigid, a steep learning curve, low-quality AI content, and it replaces your whole stack.
- **Borrow:** keeping scheduling deterministic (no LLM in the scheduling loop, so it costs nothing); auto roll-forward.
- **Avoid:** silent constant reshuffling that erodes trust; replacing the whole stack.

## Lifestack (lifestack.ai)

**What it is:** A YC (DeMind) daily planner that time-blocks your calendar around an energy curve built from wearable sleep and recovery data (Oura, WHOOP, Apple Watch, Garmin, Fitbit). ([Makerstack review](https://makerstack.co/reviews/lifestack-review/); sponsor-funded)

- **Pricing:** $7/mo, $50/yr or $120 lifetime.
- **Behaviour:** Deep work goes in peak hours and admin in low-energy hours. After poor sleep it flattens the plan. It also schedules meals, rest and workouts. A chat copilot rearranges blocks.
- **Weaknesses:** Thin integrations (Google Calendar, Trello); low scores can hurt mood.
- **Borrow:** energy or sleep as an input to daily planning; "flatten the day" after bad sleep.
- **Avoid:** making the score itself the message.

## Open Personal Agent (github.com/TogetherWeOwn/open-personal-agent)

**What it is:** An Apache-2.0 personal agent you deploy to your own Cloudflare account. The README says it's an "early skeleton… nothing here is ready for real use." 194 commits, 0 stars. ([repo](https://github.com/TogetherWeOwn/open-personal-agent))

- **Stack:** Workers plus Hono, a Durable Object `Assistant`, Workflows (`TaskWorkflow`), D1/Drizzle, R2, cron triggers. A Node self-host option.
- **Budget (the standout):**
  - **Per-user cap of $5/day (UTC) at published model prices.**
  - **Each model call reserves a worst-case cost before it starts.**
  - Rate limit of 30 turns/min.
  - Adjustable limits and warnings are planned.
- **Borrow:** a reserve-then-settle budget ledger (fits a Postgres task engine); a daily hard cap.
- **Open questions:** how it handles memory, skills and approvals (not documented yet).

## Newcomer: Comma (github.com/AFK-surf/Comma)

**What it is:** An AGPL-3.0, "sessionless" personal agent from AFK Inc., hosted at comma.surf or self-hosted. Elixir/OTP runtime; Postgres, Redis, MinIO, ClickHouse; core protocols modeled in TLA+. Channels include Telegram and Signal. ([README](https://raw.githubusercontent.com/AFK-surf/Comma/main/README.md), [TechCrunch roundup](https://techcrunch.com/2026/10/24/all-the-ai-agents-that-can-live-in-your-text-messages/))

- **Architecture:**
  - Bigger requests become **Tasks**: persistent state, each running its own loop of plan, execute, review, verify.
  - Each agent runs as an isolated process.
  - Claude Code and Codex can register as Workers.
- **Scheduling:** **"Loops"** are small programs the agent writes to watch an inbox, repo or feed. They wake the model only when needed, so a quiet hour uses no tokens. Routines deliver a daily briefing.
- **Approval:** Task states are In progress, **Needs Review**, Done. You can choose "finish on its own" or "draft only." **Side-effecting actions are logged before they run, and interrupted mutations don't auto-rerun.**
- **Borrow:** almost directly relevant: deterministic watcher code that wakes the model; Needs Review as a task state; a pre-logged side-effect journal for idempotency; outside coding agents as external workers.
- **Open questions:** profiles, budget, how mature it really is.

## Newcomer: Iris (iris-agent.co, formerly iHermes)

**What it is:** Hosted **Hermes Agent** behind iMessage, launched September 2026. Free, or Plus at $15–19/mo. Gmail read-only, Calendar read/write, Linear, Slack, and its own mailbox. ([eesel review](https://www.eesel.ai/blog/en/iris-hermes-agent-review.md); eesel is a competitor)

- **Features:**
  - Hermes skills: saved personal skills; memory you can inspect and correct.
  - "Watch" waits for a condition in a thread and drafts the next step without sending it.
  - Previews before anything consequential.
- **Changes from Hermes:** On the consumer path, Hermes-native memory, session search and cron are **turned off**; memory moved to a per-phone store.
- **Incident:** On Sept 17–19, 2026, leftover beta memory leaked other users' details into 7 replies. It recurred after the first fix.
- **Borrow:** "watch, then draft" follow-ups.
- **Lesson:** strict memory isolation between profiles is the same failure mode at a smaller scale.
- **Open question:** why they turned off Hermes cron and memory (cost? reliability?).

## Newcomer: Fambot and family assistants (Ollie, Ohai)

**What it is:** Fambot is a family "chief of staff." It connects Gmail, Google Calendar, Outlook and the WhatsApp groups parents follow, and sends a **nightly summary of the next day** plus a daily checklist. Free in beta; $3.5M pre-seed. ([TechCrunch](https://techcrunch.com/2026/09/01/fambot-introduces-an-ai-chief-of-staff-for-families/))

- **Similar apps:** Ollie ($25/mo for 150 messages, $100 for 1,000; usage-capped pricing) and Ohai (coordinates across family members, from $9.99/mo). ([roundup](https://techcrunch.com/2026/10/24/all-the-ai-agents-that-can-live-in-your-text-messages/))
- **Not documented anywhere:** how shared vs private context works between family members.
- **Borrow:** treating school and club WhatsApp groups as intake; an evening "tomorrow" brief for the family profile.
- **Open questions:** how to share a family profile while keeping personal and work private.

---

## Cross-cutting open questions

1. **Silent vs notify policy:** Poke lists explicit interrupt reasons; GAIA has urgency tiers and quiet hours; Lindy has a per-action matrix. Which combination fits Jess?
2. **Budget:** Open Personal Agent reserves worst-case cost then settles, with a daily cap. Lindy's caps are soft, and in-progress work overruns them. Should Jess's caps be hard?
3. **Waking the model:** Comma's agent-written Loops and Motion's LLM-free scheduler both keep the model out of the deterministic layer. How much of Jess's heartbeat can stay code-only?
4. **Self-improving skills:** CowAgent has Self-Evolution and Deep Dream; GAIA keeps procedural memory with gotchas. How do these compare with Hermes's skill loop (covered in the Hermes profile)?
5. **Profiles:** Carly (separate agents, each with its own identity and permissions), CowAgent (agents with separate workspaces) and Iris (per-phone tenancy after a leak) point to isolating at the storage layer. None of them documents how family members share context.
6. **Approvals in Telegram:** Poke's emoji reactions as yes/no could map to Telegram reactions or inline buttons.
