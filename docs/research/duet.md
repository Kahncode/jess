# Duet: Claude Duet (Anthropic) and OpenDuet / OpenMuse (CopilotKit): competitor notes for Jess

Researched 2026-12-13. Facts and options only, no spec decisions.

## 1. Name check

- **Commercial "Duet" = Claude Duet**, Anthropic's proactive agent app. It was announced 21 Oct 2026 as a research preview. https://9to5mac.com/2026/10/21/anthropic-takes-on-chatgpt-dots-and-meta-muse-with-claude-duet/
- **OpenDuet** is CopilotKit's MIT-licensed, self-hosted template. It describes itself as an open-source alternative to Claude Duet and says it is not affiliated with Anthropic. https://github.com/CopilotKit/OpenDuet
- **OpenMuse** is CopilotKit's earlier sibling template, cloning Meta Muse. https://github.com/CopilotKit/openmuse
- (Google once used "Duet AI" as a Workspace brand. That is unrelated and was not researched.)

---

## 2. Claude Duet (closed, Anthropic)

**What it is:** an app where you message Claude like a person and it starts work in your connected apps before you ask. It runs on its own cloud computer, keeps working after the app closes, and asks before important actions. Available on iPhone, Android, Mac and claude.ai/duet. Main source: https://support.claude.com/en/articles/17631495-get-started-with-claude-duet

**Pricing / maturity:**
- No extra cost on Pro, Max, Ultra and Team plans in 153 countries. Enterprise is a private beta through sales.
- Not available on Free plans, or on plans billed in the UK, EEA or Switzerland.
- Team plans: turns on automatically on 17 Dec 2026 unless an owner opts out.
- Research preview, launched 21 Oct 2026.

**Architecture:**
- **Model/effort:**
  - Runs on Claude Opus 5.5 and **sets effort itself**.
  - Max, Ultra and Team Premium users can pick Claude Fable 5.2 or an effort level. Higher settings use limits faster.
  - Duet decides which apps to use and how much effort a job needs.
- **Heartbeat:**
  - A **morning brief** with a day summary, top priorities and possible first steps (drafted replies).
  - **Check-ins every few hours** to advance work and follow up on quiet threads.
  - The docs say plainly that it checks at set intervals and may miss urgent items in between.
- **Routines:** natural-language schedules ("Every Friday at 3 pm") and reminders.
- **Memory/skills:**
  - Uses the Claude account's existing **memory, skills, connectors and plugins** from the first message.
  - Can search past chats; there is a "reset what Claude remembers" option.
  - Can suggest plugins (for example, a small-business plugin).
  - So the profile (memory, skills, connectors) is **account-level and shared with regular Claude**, and Duet is a harness over it.
- **Threads:** one persistent main thread plus topic **channels** that share memory.
- **Tabs:**
  - **Tasks** is a shared to-do list of active, saved and past tasks. Tasks needing input are highlighted. Adding or accepting a task starts it. Only the user can mark tasks finished (9to5mac).
  - **Make** holds finished artifacts as editable files: briefs, models, decks, dashboards.

**Check-in / approval UX:**
- Decision cards come **with a recommendation**. "Allow once" approves a single action, and standing rules are set by telling Claude or in Settings > Rules.
- Small reversible actions may happen without asking, for example saving a draft or adding a calendar event with no guests.
- It **always asks before paying**, even under a rule or in a routine. It also asks before sending messages, signing or deleting (9to5mac).
- **If approval is pending, it does the other parts of the task and comes back later.**
- Approvals and completions are posted to the main thread.

**Budget:**
- Uses the plan's five-hour and weekly limits. **Proactive work (brief, check-ins) counts only toward the weekly limit.**
- When limits are hit, the brief and check-ins pause. Routines continue only if usage credits are on. Team admins decide whether proactive work may use credits.
- Users can turn off the brief or check-ins, or "Pause all scheduled tasks".

**Tasks/calendar:** Gmail and Google Calendar. It can send email with approval and add calendar events. No calls or texts. The Slack connector is limited.

**Limits:** cannot trade, move money between accounts, or access someone else's account. No personal finance. Local files only if attached, or folders allowed in the Mac app.

---

## 3. OpenDuet (open source, CopilotKit)

- **What:** a self-hosted template for a proactive agent: morning brief, works on tasks in its own computer, comes back when it needs you. Early and in active development. https://github.com/CopilotKit/OpenDuet
- **License / maturity:** MIT. 674 stars in its first week (late Oct 2026) and 1.7k stars / 210 forks later. https://alphasignal.ai/news/copilotkit-s-openduet-gives-background-ai-agents-an-open-source-approval
  - **Dependency:** requires a CopilotKit Intelligence project for threads and memory. Telemetry is on by default (100% sampling) and can be disabled. https://www.scriptbyai.com/openduet-claude-duet-alternative/
- **Architecture:**
  - Built on **OpenBot**, CopilotKit's agent platform. The server is Hono plus the CopilotKit runtime, with a triage step and the morning brief in front.
  - The agent is any AG-UI-compatible endpoint. The default model is gpt-5.6-terra, and Anthropic is optional.
  - Each agent gets a **container** with Chromium, a `/workspace` volume, a persistent browser profile and a shell.
  - Postgres with pgvector, and MCP connectors through Composio.
  - Services: Postgres, agent computers, API server, **routine worker**, web app. Channels: web, Slack, Teams.
- **Agent vs profile split (the most relevant pattern):** the product identity lives in one folder, `openbot/examples/openduet`, with `brand.yaml`, `agents.yaml`, `channels.yaml`, `model.yaml` and `skills.yaml`. You copy the folder and point `TENANT_PACKAGE_DIR` at it. The harness is the OpenBot platform, and the "profile" (agents, skills, channels, model) is a swappable package.
- **Scheduling:** routines run "as you" through the routine worker and are managed at `/routines`. They are scheduled or event-driven, for example a morning brief or inbox triage.
- **Tasks:** keep running when the web app is closed. States: Working, Ready for review, Needs input, Failed (with "Try again"). The user marks tasks Resolved.
- **Memory/skills:**
  - Memory is viewable and you can tell it facts directly.
  - Skills are reusable instructions invoked with `/`.
  - CopilotKit Intelligence "Automatic Learning" can turn patterns from past interactions into learned skills. Details were not verified.
- **Approvals/policy:**
  - **Every action goes through one policy gateway**, which checks policy, writes an audit record, then acts.
  - Ask cards offer Allow once / Always allow / Refuse. Deny rules block actions outright.
  - The defaults ask before anything that sends, pays, signs or deletes, and messages to other people always ask.
  - An outbound check screens for card numbers and health data.
  - Passwords go through a masked box and are stored encrypted.
- **Morning brief UX:** emails needing attention, messages that can wait, calendar events, and **sources that were unavailable**. Each flagged email has a reason and a **Start** button.
- **Budget:** none documented.

## 4. OpenMuse (open source, CopilotKit)

- Announced 22 Sep 2026 (repo created 15 Sep) as "a template, not a product". MIT, but it also needs a CopilotKit Intelligence key. https://andrew.ooo/posts/openmuse-review-copilotkit-open-source-personal-agent-meta-muse-alternative/
- **Stack:**
  - Expo app (iOS, Android, web).
  - Hono API with a **durable task engine** and action reviews.
  - Playwright browser worker with per-thread Chromium profiles and "Take control".
  - Optional Linux "computer" container: non-root, read-only root filesystem, **no network**, no host mounts, commands capped at 30 seconds with saved exit receipts.
- **Goals:** public-page watchers for text changes and USD price thresholds (Goals → Track).
- **Approvals:** every email send and calendar change waits for a stored review. Tasks can be paused, resumed, cancelled, retried and approved.
- The "OpenBot bridge" was still pending at the time of that review.

---

## 5. What Jess could borrow or avoid (options)

**Borrow:**
- Duet's **morning brief plus check-ins every few hours**, with an honest statement that urgent items may be missed between intervals.
- Proactive work counted against a separate budget bucket, and proactive work **paused when the budget runs out** while explicit routines may continue.
- Decision cards **with a recommendation**.
- **Keep working on the parts that don't need approval** while waiting.
- Small reversible actions are auto-allowed; payments always ask.
- Only the human marks a task done.
- A Tasks / Make split: work in progress vs finished artifacts.
- OpenDuet's **single policy gateway with an audit log**, and the "brief lists unavailable sources" honesty line.
- The **per-profile package folder** (agents, skills, channels, model), which maps neatly to work, personal and family profiles over one harness.
- OpenMuse's durable task engine plus a no-network, read-only sandbox with exit receipts.
- Clear task states (Working / Ready for review / Needs input / Failed).

**Avoid / watch:**
- Duet ties the profile to one account with shared memory, which gives no profile isolation.
- OpenDuet and OpenMuse hard-depend on the closed CopilotKit Intelligence service for memory, and send telemetry by default.
- Neither documents budget controls.

## 6. Open questions

- Does Claude Duet have quiet hours or notification batching? It is not documented.
- How does CopilotKit "Automatic Learning" create and improve skills, and can it be used without the hosted service?
- Is there a self-hostable replacement for CopilotKit Intelligence (threads and memory) in OpenDuet?
