# Jess — Implementation plan (milestones)

Status: first pass, 14/12/26. Updated 15/12/26 to place the items added to both specs after the source-code review of
nod, Hermes and OpenClaw (reasons in [decisions.md](../spec/decisions.md)); see decision 13. Breaks the full scope of
[features/](../spec/features/00-overview.md) [features §n] and the technical spec in
[technical/](../spec/technical/00-overview.md) [tech §n] into ordered milestones. A detailed planner turns each
milestone into GitHub issues in separate sessions; this file settles **order and scope** so that the planner can unroll
it to the end without reopening those questions.

## How to use this plan
- **The design gate (D) comes first** and is human work: voice, design system and mockups are settled before any UI
  issue is created. Issues with no UI can be created and built earlier.
- Milestones are then built **in order**. Each one lists what it depends on; nothing depends on a later milestone. M18,
  M19 and M21 need nothing of M16 and M17, nor of each other: they are built beside them, M21 first (02/01/27).
- Each milestone has: **Goal**, **Depends on**, **Spikes first** (if any), **Scope** (with spec references),
  **Onboarding and settings** (what it adds to the wizard and to Settings), **Done when** (exit criteria).
- The spec is the source of truth for *what*; this plan is the source of truth for *when*; the design gate's outputs are
  the source of truth for *how it looks and sounds*. If the planner finds a spec point no milestone covers, it goes to
  the milestone whose dependencies it shares, and this file is updated.
- Scope lists are complete for the milestone, not a menu: everything listed is in, everything under "Stretch" is out.

## First use
**First use is the end of M11** (D52): by then Jess has the calendar, planning, chat, capture, the security core, the
brain, email (reading, sorting and drafting), notifications and the daily routines. Before first use, a milestone is
complete when its tests and exit criteria pass, not when someone could live with it. The rules this sets for code are in
the root [AGENTS.md](../../AGENTS.md), Critical Rules, section 3.

**First use is not 1.0.** The owner declares 1.0 after using Jess for a long time, once it is stable. Until then
anything may break when it makes Jess better, stored data included (D104): migrations may still be rewritten, and
expand/contract isn't required (D42).

## Decisions settled in this plan
1. **Design before code.** Voice, design system and mockups of the core screens are done and signed off (gate D) before
   any UI issue is created; work with no UI doesn't wait for it. Screens that D doesn't cover get a mockup as the first
   task of the milestone that introduces them.
2. **Full scope, no shadow mode.** Jess is built as the complete product, not as a migration of an existing Hermes
   setup. Shadow mode is removed from both specs: Jess always plans onto its own Jess calendar and task system, and
   every effect goes through the trust ladder with conservative defaults (ask), so there's nothing to shadow.
3. **Onboarding is built early, as a framework.** M1 delivers the wizard (a conversation of cards, each step skippable)
   and its first steps. **Every later milestone that adds something needing setup ships its own onboarding step and its
   Settings page** in the same milestone. The owner sets up their own instance through it at first use.
4. **Containers arrive when first needed:** `jess` and `postgres` in M0, `secrets` in M3, `brain` in M9, `sandbox` and
   `egress` in M11b, `home-exit` in M14 (optional). The plans of M21 need none (D213). The Compose network layout of
   [tech §1.2] is designed in M0 so later containers slot in without rework.
5. **Decision cards come first (M1)**, because onboarding, approvals and capture review all use them. Push notifications
   come later (M11); until then cards wait in the inbox.
6. **No effect leaves Jess before M8.** Until then, Jess only writes its own database, its Jess calendar and travel
   blocks. M8's effects are on your own calendar events; mail drafts start in M10.
7. **Provenance from the first model call.** `run_sources` is recorded from M6; the confidentiality check is enforced
   from M8 (items, projects, threads); brain links ("same person or organisation") extend it in M9.
8. **The solver ships without AI (M5).** Items entered by hand can be planned before any model is wired. AI-filled
   fields (mode, estimate…) arrive with capture in M7.
9. **Capacity starts conservative.** From M5 the solver plans to your daily limit rule (D85); from M16, capacity is
   learned from the first answers, with no learning month (D202).
10. **Time-zone modes from the start, trips later.** Every series, window and reminder stores its zone mode (follows me
    / fixed) from M2, resolving "follows me" to the home zone; trips change the current zone in M17. Out-of-office
    events mean "fully off" from M5; described time-off rules come in M17.
11. **In the main plan (not stretch):** Slack, browser actions with live-view handoff, models from a Claude or ChatGPT
    plan.
12. **Stretch, after the end of this plan:** listed at the bottom; not designed for beyond keeping the interfaces in the
    spec open.
13. **Placing the 15/12/26 additions** (each in the milestone that already owns its area):
    - **Security self-check** (`jess doctor --security`) starts in M0 with the checks that exist then, and every later
      milestone extends it with its own; **no insecure defaults** is part of the definition of done.
    - **Vault hardening** (associated data, key-check row, key file checks, never a new key over existing data, allowed
      hosts in the inventory) in M3, when the vault is built.
    - **Wake failure policy** (preflight, backoff, one alert per incident, sticky "needs you", `progress` result, gentle
      restart) and **conditions with saved state** in M2.
    - **Leases and fence tokens, parked runs for background approvals, the stable/per-run context with its cache test,
      the capped human part of always-on context, flush before compaction** in M6, with the harness.
    - **Declines, target re-checks, the untrusted-source list, untrusted-text markers and the invariant tests** in M8.
      **Placeholders, per-run isolation and hardening** in M11b, the **sub-run denylist** in M14 (D116).
    - **Fact confidence and the core facts page** in M9, with the brain; GBrain's comparison with a plain Postgres
      baseline in the M9 brain spike.
    - **"Never raise the same issue twice"** in M11, with the notification gate (on the card, D161).
    - **Scripts first, the script library and the code curator** in M12, which is rewritten around them.
    - **Payments** were specced on 02/01/27, before M19 (D215, D216). **Budget** ideas stay parked; M6 builds the
      compute budget as currently specced.

## Definition of done (every milestone)
- CI green: ruff, type check, pytest, migrations up and down (expand/contract from 1.0), front-end type check and
  Vitest, image build [tech §1.17].
- New behaviour has tests at the right level; anything the security model depends on has a security test, and any new
  rule no run may break gets an invariant test [tech §1.17].
- **No insecure defaults:** every new security-relevant setting ships in its safe position, and the security self-check
  covers it [tech §1.18; features §2].
- **UI built from the design system's components and tokens, matching the signed-off mockups; all copy follows the voice
  guide** (gate D).
- The nightly end-to-end suite (fake Google, fake MCP, Playwright on the PWA) is extended to cover the milestone's main
  flow, once that suite exists (M4).
- Every write goes through the command layer (change sets, undo, Activity) [tech §2.1].
- Onboarding step and Settings page for anything that needs setup (decision 3).
- A released image that the host updater installs and can roll back [tech §1.10].

## Milestones

| Milestone | About |
| --- | --- |
| [D](01-gate-d-to-m5.md#d--design-gate-voice-design-system-mockups-human-work) | Design gate: voice, design system, mockups (human work) |
| [M0](01-gate-d-to-m5.md#m0--bootstrap-and-platform) | Bootstrap and platform |
| [M1](01-gate-d-to-m5.md#m1--core-data-app-shell-decision-cards-and-onboarding-frame) | Core data, app shell, decision cards and onboarding frame |
| [M2](01-gate-d-to-m5.md#m2--time-engine) | Time engine |
| [M3](01-gate-d-to-m5.md#m3--vault-recovery-kit-backups-and-heartbeat) | Vault, recovery kit, backups and heartbeat |
| [M4](01-gate-d-to-m5.md#m4--google-and-the-calendar-mirror) | Google and the calendar mirror |
| [M5](01-gate-d-to-m5.md#m5--scheduling-windows-rules-solver-travel) | Scheduling: windows, rules, solver, travel |
| [M6](02-m6-to-m12.md#m6--ai-layer-budget-and-chat) | AI layer, budget and chat |
| [M7](02-m6-to-m12.md#m7--capture-triage-voice-input-and-the-working-agreement) | Capture, triage, voice input and the working agreement |
| [M8](02-m6-to-m12.md#m8--effects-approvals-and-trust) | Effects, approvals and trust |
| [M9](02-m6-to-m12.md#m9--brain) | Brain |
| [M10](02-m6-to-m12.md#m10--email-and-follow-ups) | Email and follow-ups |
| [M11](02-m6-to-m12.md#m11--notifications-inbox-and-routines) | Notifications, inbox and routines |
| [M11b](02-m6-to-m12.md#m11b--sandbox-and-egress) | Sandbox and egress |
| [M12](02-m6-to-m12.md#m12--script-library-skills-and-self-learning) | Script library, skills and self-learning |
| [M13](03-m13-to-m21.md#m13--import-from-other-assistants-and-tools) | Import from other assistants and tools |
| [M14](03-m13-to-m21.md#m14--the-web-and-any-app-you-use) | The web, and any app you use |
| [M15](03-m13-to-m21.md#m15--jesss-own-work-delegation-working-together-slow-burn) | Jess's own work: delegation, working together, slow burn |
| [M16](03-m13-to-m21.md#m16--capacity-coaching-goals-and-progress) | Capacity, coaching, goals and progress |
| [M17](03-m13-to-m21.md#m17--trips-and-time-off) | Trips and time off |
| [M18](03-m13-to-m21.md#m18--views-and-files) | Views and files |
| [M19](03-m13-to-m21.md#m19--browser-actions-and-purchases) | Browser actions and purchases |
| [M20](03-m13-to-m21.md#m20--slack-whatsapp-linkedin-and-live-voice) | Slack, WhatsApp, LinkedIn and live voice |
| [M21](03-m13-to-m21.md#m21--models-from-several-places) | Models from several places |

## Stretch (after M20; not built in this plan)
- Discord channel [features §22].
- Payment systems made for agents, each once a person can use it, and the card's security code kept by Jess (D216) [tech
  §6.4].

- Self-hosted Whisper for speech to text [tech §6.3].
- Family members as separate users (multi-user) [features §4].
- Microsoft 365 and other core connectors behind the same interface [features §18b].
- Richer generative UI beyond the card templates [features §9b].
- Dedicated dashboards per life area [features §19b].
- An own email address for Jess [features §22].
- Off-site backup cleanup beyond the size-watch card [tech §2.8].
- Compute-budget extras (cost estimates on routine creation, per-task spend check-ins, anomaly breaker, per-run
  ceilings): **pending the budget discussion** ([budget-notes.md](../spec/backlog/budget-notes.md)), which may move some
  of them into M6 [features §21].
- Real inbound webhooks through Tailscale Funnel [tech §1.9].
- A full CRM: pipelines, deals, teams ([crm-notes.md](../spec/backlog/crm-notes.md)) [features §16c].
