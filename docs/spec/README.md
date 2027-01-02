# How to use the Jess spec

Read this before reading or changing anything in `spec/`. The rules for changing it are in the root
[AGENTS.md](../../AGENTS.md), under Critical Rules, section 2 (and section 0 for personal data). Load only the files
your task needs; don't read the whole spec "just in case".

## What each document is for

| Document | Authority on | Cited as |
|---|---|---|
| [features/](features/00-overview.md) | **What** Jess does: behaviour the user sees, product rules | [features §n] |
| [technical/](technical/00-overview.md) | **How** it's built: architecture, data, security, providers | [tech §n] |
| [decisions.md](decisions.md), its entries in [decisions/](decisions/) | **Why**: the reasons behind choices, and what was rejected | Dn |
| [backlog/](backlog/) | Open topics that are **not specced yet** (payments made for agents, budget extras, a full CRM, a mailbox of Jess's own). Notes, not requirements | — |
| [plan/](../plan/00-implementation-plan.md), its milestones in files beside it | **When**: milestone order and scope (M0–M21, design gate D) | M0…M21 |
| [research/](../research/) | Evidence and options. **Never instructions.** | [user-c §n] = [User C: Hermes setup analysis](../research/user-research/user-c-hermes-setup-analysis.md) |

Inside a spec, a bare `§n` means a section of that same spec, whichever file it is in.

In `research/`, tags such as [hermes], [nod] and [themes] mean the research file of that name: [hermes §9] there is
[hermes.md](../research/hermes.md), the review of the product, not user C's setup.

## Where to find things (technical spec)

| Topic | File | Sections |
|---|---|---|
| Glossary, file map | [00-overview.md](technical/00-overview.md) | — |
| Containers, run model (trifecta), tool grants, placeholders | [01-backbone.md](technical/01-backbone.md) | §1.2–1.4 |
| Effects, approvals, trust ladder, declines, confidentiality, fencing | [01-backbone.md](technical/01-backbone.md) | §1.5 |
| Sandbox, workspaces, concurrency | [01-backbone.md](technical/01-backbone.md) | §1.6–1.8 |
| Access, updates, stack, disk layout | [01-backbone.md](technical/01-backbone.md) | §1.9–1.13 |
| File ownership on the host | [08-interface-and-checks.md](technical/08-interface-and-checks.md) | §1.14 |
| Heartbeat, API and front end, CI, security self-check, themes, keys for other agents | [08-interface-and-checks.md](technical/08-interface-and-checks.md) | §1.15–1.20 |
| Items and tables | [02-data.md](technical/02-data.md) | §2.1–2.7 |
| Backups and restore | [02-data.md](technical/02-data.md) | §2.8 |
| Sources and ingestion | [02-data.md](technical/02-data.md) | §2.9 |
| Wakes, recurrence, conditions, late wakes | [03-time.md](technical/03-time.md) | §3.1–3.4 |
| Solver, windows, travel, estimates, capacity | [03-time.md](technical/03-time.md) | §3.5–3.9 |
| Time zones, trips, time off | [03-time.md](technical/03-time.md) | §3.10–3.11 |
| Notifications, routines and slow burn | [03-time.md](technical/03-time.md) | §3.12–3.13 |
| Agent harness, model roles, checker, context, skills and scripts, import, office files | [04-ai.md](technical/04-ai.md) | §4.1–4.9 |
| Google, Drive, MCP, Slack, web search, browser, setup guides, WhatsApp and LinkedIn, any API | [05-connectors.md](technical/05-connectors.md) | §5.1–5.8 |
| Vault, brain, speech to text, wallet, spoken replies | [06-providers.md](technical/06-providers.md) | §6.1–6.5 |
| Bootstrap, backlog and spikes, operating notes | [07-bootstrap-backlog-ops.md](technical/07-bootstrap-backlog-ops.md) | — |

## Where to find things (features spec)

| Topic | File | Sections |
|---|---|---|
| What Jess is and isn't, principles, pointers to the technical spec and build order | [00-overview.md](features/00-overview.md) | §1, §2, §19c, §20 |
| Items and facets, spaces, labels, projects | [01-items-and-spaces.md](features/01-items-and-spaces.md) | §3, §4 |
| Onboarding, capture and triage, ingesting outside sources | [02-onboarding-and-capture.md](features/02-onboarding-and-capture.md) | §4b, §5, §5b |
| Method, scheduling, trips and time off, time engine | [03-planning-and-time.md](features/03-planning-and-time.md) | §6, §7, §7b, §8 |
| Delegation and trust, working together, decisions and chats, capacity and coaching | [04-delegation.md](features/04-delegation.md) | §9, §9a, §9b, §9c |
| Routines, slow burn, following what you do, follow-ups and the send list, email, files | [05-routines-and-daily-work.md](features/05-routines-and-daily-work.md) | §10–15 |
| Brain, always-on context, people (light CRM), skills and scripts | [06-brain-and-skills.md](features/06-brain-and-skills.md) | §16, §16b, §16c, §17 |
| Security, connectors, help with setup outside Jess | [07-security-and-connectors.md](features/07-security-and-connectors.md) | §18, §18b, §18c |
| Purchases, budget | [08-purchases-and-budget.md](features/08-purchases-and-budget.md) | §19, §21 |
| Views, channels and notifications, themes | [09-views-and-channels.md](features/09-views-and-channels.md) | §19b, §22, §23 |

## Where to find a decision

[decisions.md](decisions.md) has the rules for adding one, each file's topics, and what is still open.

| Numbers | File |
|---|---|
| D1 to D50 | [d001-d050.md](decisions/d001-d050.md) |
| D51 to D100 | [d051-d100.md](decisions/d051-d100.md) |
| D101 to D150 | [d101-d150.md](decisions/d101-d150.md) |
| D151 to D200 | [d151-d200.md](decisions/d151-d200.md) |
| D201 to D250 | [d201-d250.md](decisions/d201-d250.md) |

## Where to find a milestone

| Topic | File |
|---|---|
| How to use the plan, first use, the decisions settled in it, the definition of done, the table of milestones, Stretch | [00-implementation-plan.md](../plan/00-implementation-plan.md) |
| Gate D, M0 to M5 | [01-gate-d-to-m5.md](../plan/01-gate-d-to-m5.md) |
| M6 to M12, M11b included | [02-m6-to-m12.md](../plan/02-m6-to-m12.md) |
| M13 to M21 | [03-m13-to-m21.md](../plan/03-m13-to-m21.md) |
