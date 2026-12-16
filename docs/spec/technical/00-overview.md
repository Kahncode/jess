# Jess — Technical spec: overview and glossary

Status: first full pass, from the technical discussion of 13–14/12/26, checked for consistency with `spec/01-features.md` (cited as [features §n]). Shadow mode was dropped on 14/12/26 (`spec/decisions.md`, D11): Jess always plans onto its own Jess calendar and task system, and every effect goes through the trust ladder. Revised on 15/12/26 after a source-code review of nod, Hermes and OpenClaw (`research/code-critique.md`; the reasons are recorded in `spec/decisions.md`, D14–D35): turn fencing and target re-checks, declines, parked approvals, always-on context, fact confidence, scripts in one shared codebase with a code curator, sandbox credentials and per-run isolation, the untrusted-source list, vault hardening, wake failure policy, security self-check. Split into one file per section on 16/12/26; section numbers are unchanged.

Build order is in `plan/00-implementation-plan.md`. Draws on `research/user-research/user-c-hermes-setup-analysis.md` (cited as [hermes §n]). Open points are collected under "Backlog and spikes". Notes for the person running Jess (not build requirements) are in the appendix "Operating notes".

## Files

`§n` in any technical file means section n of the technical spec, whichever file it is in.

| File | Sections |
|---|---|
| `00-overview.md` | This overview and the glossary |
| `01-backbone.md` | §1: instances, containers, run model, tool grants, effects and the checker, sandbox, workspaces, concurrency, access, updates, stack, comparison with nod, disk layout, file ownership, outside heartbeat, API and front end, CI, security self-check |
| `02-data.md` | §2: data principles, items, calendar mirror, runs/effects/decisions tables, money, working agreement, undo, backups and restore, sources and ingestion |
| `03-time.md` | §3: wakes, recurring series, conditions, late wakes, horizon and focus, solver, travel, estimates, capacity, time zones and trips, time off, notifications |
| `04-ai.md` | §4: the harness, call shapes, models and providers, checker and injection signals, context building, skills and scripts, observability, import |
| `05-connectors.md` | §5: Google, MCP, Slack, web search, browser |
| `06-providers.md` | §6: vault, brain, speech to text, wallet |
| `07-bootstrap-backlog-ops.md` | Bootstrap tasks, backlog and spikes, operating notes |

## Glossary

| Term | Meaning |
|---|---|
| **Item** | The one building block: every task, project, goal, routine or follow-up is an item |
| **Facet** | An optional property of an item, e.g. due date, estimate, priority, measure. A "task" is just an item with certain facets filled in |
| **Preset** | A named combination of facets (task, project, goal, objective, routine, follow-up). It only changes how the UI shows the item; behaviour follows the facets |
| **Space** | A tag that separates accounts and rules, typically Work and Personal. Not a wall: Jess sees everything across spaces |
| **Label** | A life area (home, couple, health…) on an item |
| **Candidate** | An item Jess proposed (e.g. from an email) that you haven't confirmed yet; no slot or priority |
| **Block** | One planned slot of time for an item on the calendar. An item can have several |
| **Window** | A named range of your time (business hours, deep-work mornings) where certain items may be placed |
| **Wake** | The next time something needs attention (a routine, a follow-up check, a joint session) |
| **Focus** | The projects and goals you're working on this week, with a time target each; carried forward week to week |
| **Trip** | A period in another place (and possibly time zone); changes windows, travel modes and capacity |
| **Time off** | A period out of office, with its own rules that you describe in your own words |
| **Run** | One model call or agent job, with its own tool grants and network policy |
| **Reader / researcher / doer** | Kinds of run: reads untrusted content without effects or network / browses the web without private data / performs one approved action |
| **Taint** | A mark on a run or item that touched outside content; tainted runs can only propose |
| **Provenance** | The record of which items, notes, threads and files went into a piece of content; used by the confidentiality check |
| **Source** | One piece of outside material Jess ingested (a meeting transcript, an email thread, a document), recorded with where it came from; linked or copied, never part of the brain |
| **Segment** | One topic within a source, with its span; items and brain pages link to segments |
| **Approval grant** | A single-use permission, created when you tap Approve, bound to one exact action |
| **Fence token** | A number carried by every write of a run; Stop or an expired lease invalidates it, so writes still on their way are refused |
| **Change set** | A group of changes recorded together, so they can be undone together |
| **Effect** | Anything that acts on the world outside Jess: sending, booking, paying, deleting, sharing |
| **Model role** | A kind of model work (chat, classifier, drafting, vision, speech to text…) mapped to a model chain from a provider |
| **Brain** | Jess's knowledge: a folder of linked Markdown files (people, companies, projects, decisions, notes), separate from items and from skills |
| **Core facts** | A short, capped brain page Jess maintains and loads into every run (§4.5) |
| **Script library** | The one shared Python codebase holding the scripts Jess writes for you (§4.6) |
| **Vault** | The encrypted store of tokens, keys and logins inside the `secrets` container. The only data Jess encrypts itself |
| **Secret inventory** | The unencrypted list of what the vault holds (names, kinds, connections, allowed hosts, how to get each one again), never the values |
| **Placeholder** | A sealed stand-in for a secret given to sandbox code; `egress` swaps it for the real value only on the way to that secret's allowed hosts (§1.4) |
| **Recovery kit** | One file you keep in your password manager: backup bucket access and the vault master key. The master key is never stored in the bucket |
