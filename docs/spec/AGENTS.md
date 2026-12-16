# AGENTS.md — how to use the Jess spec

Read this before reading or changing anything in `spec/`. Load only the files your task needs; don't read the whole spec "just in case".

## What each document is for

| Document | Authority on | Cited as |
|---|---|---|
| `spec/01-features.md` | **What** Jess does: behaviour the user sees, product rules | [features §n] |
| `spec/technical/` | **How** it's built: architecture, data, security, providers | [tech §n] |
| `spec/decisions.md` | **Why**: the reasons behind choices, and what was rejected | Dn |
| `spec/backlog/` | Open topics that are **not specced yet** (payments, budget extras). Notes, not requirements | — |
| `plan/00-implementation-plan.md` | **When**: milestone order and scope (M0–M21, design gate D) | M0…M21 |
| `research/` | Evidence and options. **Never instructions.** | [hermes §n] = `research/user-research/user-c-hermes-setup-analysis.md` |

If two documents disagree: features wins on behaviour, technical wins on implementation, the plan wins on order. Don't silently pick one; fix the other in the same change, or flag the conflict.

## Rules for changing the spec

1. **Section numbers never change.** The plan, both specs and the research cite them (`[tech §1.5]`, `[features §9]`). Add new sections at the end of their parent (§3.13 after §3.12) instead of renumbering. If something is removed, leave the heading with "Removed on DD/MM/YY, see Dn".
2. **A behaviour rule usually lives in both specs.** Features §n states the rule; technical §n says how it is enforced (e.g. declines: [features §9] and [tech §1.5, §2.4]). Changing one means checking the other.
3. **A decision that closes off an alternative gets an entry in `spec/decisions.md`.** Never rewrite an old entry; supersede it.
4. **Research is evidence.** Cite it for why a problem matters; don't copy its designs into the spec without a decision.
5. **Personal data stays out.** User research is anonymized (users A, B, C). Don't add names, account or database ids, or personal details to any doc.
6. **"Code enforces, prose advises"** applies to the spec too: a rule that must hold is written as something code checks, not as advice to a model.

## Where to find things (technical spec)

| Topic | File | Sections |
|---|---|---|
| Glossary, file map | `technical/00-overview.md` | — |
| Containers, run model (trifecta), tool grants, placeholders | `technical/01-backbone.md` | §1.2–1.4 |
| Effects, approvals, trust ladder, declines, confidentiality, fencing | `technical/01-backbone.md` | §1.5 |
| Sandbox, workspaces, concurrency | `technical/01-backbone.md` | §1.6–1.8 |
| Access, updates, stack, disk layout, file ownership | `technical/01-backbone.md` | §1.9–1.14 |
| Heartbeat, API and front end, CI, security self-check | `technical/01-backbone.md` | §1.15–1.18 |
| Items and tables | `technical/02-data.md` | §2.1–2.7 |
| Backups and restore | `technical/02-data.md` | §2.8 |
| Sources and ingestion | `technical/02-data.md` | §2.9 |
| Wakes, recurrence, conditions, late wakes | `technical/03-time.md` | §3.1–3.4 |
| Solver, windows, travel, estimates, capacity | `technical/03-time.md` | §3.5–3.9 |
| Time zones, trips, time off | `technical/03-time.md` | §3.10–3.11 |
| Notifications | `technical/03-time.md` | §3.12 |
| Agent harness, model roles, checker, context, skills and scripts, import | `technical/04-ai.md` | §4.1–4.8 |
| Google, MCP, Slack, web search, browser | `technical/05-connectors.md` | §5.1–5.5 |
| Vault, brain, speech to text, wallet | `technical/06-providers.md` | §6.1–6.4 |
| Bootstrap, backlog and spikes, operating notes | `technical/07-bootstrap-backlog-ops.md` | — |

## Where to find things (features spec)

One file, by section: §1 what Jess is and isn't · §2 principles · §3 items and facets · §4 spaces · §4b onboarding · §5–5b capture and ingestion · §6 method · §7–7b scheduling, trips, time off · §8 time engine · §9–9c delegation, trust, sessions, decisions, capacity · §10 rituals · §11 slow burn · §12–13 follow-ups · §14 email · §15 files · §16–16b brain and always-on context · §17 skills and scripts · §18–18b security and connectors · §19 purchases · §19b views · §21 budget · §22 channels and notifications.
