# Jess — Technical spec: overview and glossary

How Jess is built. What it does is in the [features spec](../features/00-overview.md), and the reasons behind choices are in [decisions.md](../decisions.md). The [spec README](../README.md) explains citations such as [features §n] and [user-c §n].

Build order is in [00-implementation-plan.md](../../plan/00-implementation-plan.md). Open points are collected under "Backlog and spikes" in [07-bootstrap-backlog-ops.md](07-bootstrap-backlog-ops.md). Notes for the person running Jess (not build requirements) are in its appendix "Operating notes".

## Files

`§n` in any technical file means section n of the technical spec, whichever file it is in.

| File | Sections |
|---|---|
| [00-overview.md](00-overview.md) | This overview and the glossary |
| [01-backbone.md](01-backbone.md) | §1: instances, containers, run model, tool grants, effects and the checker, sandbox, workspaces, concurrency, access, updates, stack, comparison with nod, disk layout (§1.1 to §1.13) |
| [02-data.md](02-data.md) | §2: data principles, items, calendar mirror, runs/effects/decisions tables, money, working agreement, undo, backups and restore, sources and ingestion |
| [03-time.md](03-time.md) | §3: wakes, recurring series, conditions, late wakes, horizon and weekly objectives, solver, travel, estimates, capacity, time zones and trips, time off, notifications |
| [04-ai.md](04-ai.md) | §4: the harness, call shapes, models and providers, checker and injection signals, context building, skills and scripts, observability, import |
| [05-connectors.md](05-connectors.md) | §5: Google, MCP, Slack, web search, browser |
| [06-providers.md](06-providers.md) | §6: vault, brain, speech to text, wallet |
| [07-bootstrap-backlog-ops.md](07-bootstrap-backlog-ops.md) | Bootstrap tasks, backlog and spikes, operating notes |
| [08-interface-and-checks.md](08-interface-and-checks.md) | §1, continued: file ownership, outside heartbeat, API and front end, CI, security self-check, themes, keys for other agents (§1.14 to §1.20) |

## Glossary

| Term | Meaning |
|---|---|
| **Item** | The one building block: every task, project, goal, routine or follow-up is an item |
| **Facet** | An optional property of an item, e.g. due date, estimate, priority, measure. A "task" is just an item with certain facets filled in |
| **Preset** | A named combination of facets (task, project, goal, objective, routine, follow-up). It only changes how the UI shows the item; behaviour follows the facets |
| **Space** | A tag that separates accounts and rules, typically Work and Personal. Not a wall: Jess sees everything across spaces |
| **Label** | A life area (home, couple, health…) on an item |
| **Candidate** | An item Jess proposed (e.g. from an email) that you haven't confirmed yet, or a line you added that isn't sorted yet; no slot, and no priority but the one you typed |
| **Block** | One planned slot of time for an item on the calendar. An item can have several |
| **Window** | A named range of your time (business hours, deep-work mornings) where certain items may be placed |
| **Wake** | The next time something needs attention (a routine, a follow-up check, a task you do together) |
| **Occurrence** | One time a repeating item comes: due, done, missed or skipped, and movable on its own (§3.2) |
| **Weekly objective** | An item chosen for a week: a task, a project or a result with several tasks. Not the same as its due date. The week's plan starts from them (§3.5) |
| **Trip** | A period in another place (and possibly time zone); changes windows, travel modes and capacity |
| **Time off** | A period out of office, with its own rules that you describe in your own words |
| **Run** | One model call or agent job, with its own tool grants and network policy |
| **Reader / researcher / doer** | Kinds of run: reads untrusted content without effects or network / browses the web without private data / performs one approved action |
| **Taint** | A mark on a run or item that touched outside content; a tainted run reaches someone unseen only if you allowed them by name (§1.3) |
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
| **Theme** | The user's own CSS, fonts and images, changing how Jess looks (§1.19). Light and dark are **modes**, not themes |
| **Script library** | The one shared Python codebase holding the scripts Jess writes for you (§4.6) |
| **Vault** | The encrypted store of tokens, keys and logins inside the `secrets` container. The only data Jess encrypts itself |
| **Secret inventory** | The unencrypted list of what the vault holds (names, kinds, connections, allowed hosts, how to get each one again), never the values |
| **Placeholder** | A sealed stand-in for a secret given to sandbox code; `egress` swaps it for the real value only on the way to that secret's allowed hosts (§1.4) |
| **Recovery kit** | One file you keep in your password manager: backup bucket access and the vault master key. The master key is never stored in the bucket |
