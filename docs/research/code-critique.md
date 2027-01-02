# Jess vs the code of Nod, Hermes and OpenClaw: combined critique

Written 14/12/26. Three agents each read one codebase and critiqued the features and technical specs (then one file each, since split into [features/](../spec/features/00-overview.md) and [technical/](../spec/technical/00-overview.md) with the same section numbers) against it. What was decided from this critique is in [the decisions](../spec/decisions/d001-d050.md) (D14–D35). Their findings, with file and line references, are merged into [nod.md](nod.md), [hermes.md](hermes.md) and [openclaw.md](openclaw.md) ("Source code review" section in each). The key citations were checked against the source by hand before this summary was written. Those files were first written from docs only; section 4 lists where the code showed the docs to be wrong (now corrected inline in each file).

Commits read: nod `main` (14/12/26), hermes-agent `776a61c`, openclaw `97c331a5`.

## 1. What the code confirms about Jess's design

These choices are better than what all three projects ship, so keep them:

- **Broker with approval grants and narrow scopes.** Hermes's unapproved email had a concrete cause. Its Google skill requests `gmail.send` and full Drive and Calendar scopes. Sending is a plain `python google_api.py gmail send` terminal command, and none of the approval rules matches it. Hermes has about 11k lines of shell-command parsing but no check on effects like sending.
- **Per-run network policy (`egress`).** Nod's sandbox can reach the whole public internet, with only private address ranges blocked, and an LLM reviews each bash command. OpenClaw's sandbox is off by default, and its default exec mode runs any shell command on the host with no prompt. Hermes runs commands on the host by default, and its egress proxy is off.
- **Encrypted vault.** OpenClaw stores secrets in plain text in its database.
- **Taint and tool-less readers.** None of the three tracks taint. All three only wrap outside content in "untrusted" markers, and a run that read an email keeps all its tools.
- **"Code enforces, prose advises."** OpenClaw shows what happens otherwise:
  - "Blocked after 3 repeats" is a prompt instruction with no counter behind it.
  - The agent can resume its own goal, which resets its token budget.
  - The workflow plugin's approval is a `true`/`false` value the model supplies itself.
  - Policy in AGENTS.md that runs over the size limit is saved by matching lines that contain "must" or "never".
- **Typed wake results.** Models mangled Hermes's `[SILENT]` token so often that it now needs fuzzy matching.
- **Late limits on missed wakes.** OpenClaw replays up to 5 missed runs after a restart and has no idea of a run being too late to be useful.
- **MCP tool descriptions pinned at connect time.** Hermes accepts changed descriptions without telling anyone.
- **A hard monthly cap.** None of the three has a spend cap in core. Hermes removed its default turn limit.

## 2. Changes recommended, ranked

### Tier 1: change the spec before building

**1. The checker should be able to approve when your own words cover the action.** *(Nod)*
- Nod's whole security model rests on one question: do the owner's own words cover this exact action?
  - The checker sees only the user's messages, the user's scheduled instructions and standing rules, and the action with its exact arguments. It never sees pages, emails or tool output.
  - It returns `{run, source: "message:N" | "schedule:N" | "rules" | "read"}`.
  - Code checks that the cited source exists and is allowed to authorize that kind of action. The quote is stored as the reason the action ran.
  - In background runs, an undecided check throws, and nothing runs.
- Jess's spec says the opposite ("Jev can block, never approve") and leaves the rest to the trust ladder. "Send Marc the draft we just wrote" then either raises a card or depends on a broad standing setting. Nod covers that case with no card and a stronger guarantee.
- **Proposal:**
  - A "covered by your words" basis comes first: the checker cites, code validates, and the effect records the quote.
  - The provenance and confidentiality veto and the money and deletion limits sit in front of it as hard vetoes.
  - The trust ladder stays for things you didn't ask for directly: Jess's own initiatives and routines.
- **Port, don't write from scratch.** Nod is Apache-2.0. Its Jev setup asks about 25 narrow questions:
  - Is this a read? Is it private preparation? Was it requested directly?
  - Does it conflict with the user's recipient, amount, date or deadline?
  - Is there an "ask me first" rule?
  
  A gradient-boosted tree combines the answers. It ships as JSON (`trust-jev-model.json`), with hard vetoes in front.
- Free-text replies to a yes/no card count only at ≥ 0.99 confidence.

**2. A trust-check test set is a design-gate deliverable.** *(Nod)*
- Nod has 445 scenarios, including approval phrasing in French and Spanish held back from training.
- Jess should copy their shapes (ambiguous recipient, just over budget, cancel one of two, isolation of background work). No checker model change goes live without passing them. Jess already runs evals on model switches, so this fits.

**3. The agent never writes memory or the brain directly.** *(Nod, OpenClaw, Hermes)*
- Nod's agent has no way to write memory. A separate curator job:
  - reads only your own messages, at least 10 minutes old, without attachments;
  - rejects any inferred fact whose quote isn't found word for word in one of your messages (checked in code).
  
  This is behind its "0 of 216 planted false memories" figure.
- Jess's tool list includes "brain: remember, link, correct". A tainted run can't send anything, but it can plant a fact that later steers clean runs.
- **Proposal:**
  - The agent proposes; a curator writes.
  - Facts from you need a cited message, and inferred facts need a verbatim quote.
  - Facts from outside sources are stored only as "claimed by source X" and keep the source run's taint.
  - Consolidation skips tainted sources.

**4. Reflection after a tainted run produces quarantined drafts only.** *(all three)*
- Hermes's review reads the whole transcript every 10 tool steps, including web, email and MCP text, and writes skills straight away. Nothing scans or stages them by default. That gives a prompt injection a way to persist.
- OpenClaw separates sessions by type (no learning from scheduled runs), but an interactive chat where you pasted an email still feeds learning.
- §4.6 should say that a reflection job is itself tainted when its source run was tainted. Its output is a draft in quarantine, never an edit applied through the trust ladder.

**5. A per-run spend ceiling that the run can't raise.** *(all three)*
- Features §21 lists per-task check-ins as "not now". All three reports disagree.
- Nod's check-in is about 15 lines: total the cost since your last message, then pause and ask past $X.
- **Proposal:**
  - `max_cost` per run kind, checked when the cost is reserved.
  - Sub-runs draw from the parent run's reservation.
  - Raising the limit is a card you answer, never a tool call.
  - A run stopped by the cap ends as "stopped because of budget" with its partial result kept. Hermes removed its turn cap because truncation was silent.

### Tier 2: fill gaps in the spec

**6. How sandbox scripts reach authenticated APIs.** *(OpenClaw, Hermes)*
- The spec says "a narrow per-run grant" but not how it works.
- OpenClaw already has a working design:
  - the script gets a sealed placeholder in its environment;
  - the egress proxy swaps in the real secret only for that secret's `allowed_hosts`, and fails closed on an unknown placeholder;
  - the swap stops working when the run ends.
- Hermes ships the same idea as iron-proxy (`ironsh/iron-proxy`).
- Put this in `egress`, add `allowed_hosts` to the secret inventory, and evaluate iron-proxy before building our own.

**7. Isolate each run inside the sandbox.** *(OpenClaw)*
- With one container and separate Unix users per run, runs share a process table and `/tmp`.
- Run each one in `bubblewrap` or `nsjail` inside the container: its own pid, mount and network namespaces, a per-run tmpfs and resource limits.
- Copy OpenClaw's container hardening: read-only root, all capabilities dropped, `no-new-privileges`, pids, memory and CPU limits, size-bounded tmpfs, and seccomp checks. Add a validate step that refuses weaker settings.
- Start each run with an empty environment (an allowlist). Hermes uses a blocklist, so secrets with unknown names leak through.

**8. Turn fencing and checking the target again.** *(Nod)*
- Every write carries a lease and a fence token, so Stop refuses writes already in flight.
- Before an approved action runs, check that its target hasn't changed: the Gmail draft, the Calendar event's etag, the connected account. If it has, ask again.
- Jess's grant bound to a message hash covers sends. Extend it to edits and deletes of things that already exist.

**9. List every untrusted source; taint is the default.** *(Hermes)*
- Hermes marks only web, browser and MCP results as untrusted. Email read through scripts and terminal output reach the model unmarked.
- §1.3 should list every untrusted source:
  - email bodies and attachments;
  - calendar invite text written by others;
  - Drive files shared by others;
  - results from "mixed" connectors;
  - Slack messages from others;
  - imports;
  - sandbox output from anything that fetched content;
  - brain pages built from outside claims.
- Every new tool is untrusted until it declares otherwise.

**10. Failure policy for wakes.** *(Hermes, OpenClaw)*
- **Checks before any model call:** keys, connections and skills. A problem raises one "blocked" alert, not one per tick.
- **Retries** with backoff: 30 s, 1 min, 5 min, 15 min, 60 min.
- **Alerts:** one per incident, matched by a normalised error signature, with a cooldown and a reminder.
- **Sticky flags:** "needs you" stays flagged until a later run makes progress.
- **New result:** add `progress` to the typed results.
- **After a restart:** cap the immediate catch-up runs and delay agent wakes by about 2 minutes.

Without this, the "failure of something you depend on" notification will spam.

**11. Background agent work runs in a restricted mode.** *(Nod)*
- Nod's background worker can read, prepare and notify, but it can't change connected apps.
- Make that the default for agent-rung wakes. Effects happen only through a card.
- Copy Nod's per-matter fingerprint (`matterKey` + `materialChange`). Then the same issue isn't raised twice, and a dismissed one comes back only when something material changes.

**12. A small, capped "core facts" memory that is always loaded.** *(Hermes)*
- Retrieval misses what nobody searches for. Hermes keeps 2,200 + 1,375 characters always in context:
  - frozen for each session;
  - when it's full, the agent has to consolidate it.
- Jess has the brain and agreement fields but no such layer. Add one brain page that goes into the cached prefix.

**13. Save details before a long chat is compacted.** *(OpenClaw)*
- Jess distills a chat only when it ends, so a long chat can compact and lose details first.
- About 4k tokens before compaction, run a structured distill (item updates, brain facts with sources).

### Tier 3: simplify

**14. GBrain: keep it, but let the brain spike decide against a baseline.** *(Hermes and OpenClaw agents suggested dropping it. Revised 14/12/26 after the owner's pushback)*
- The agents' case: OpenClaw's whole hybrid search is about 300 lines over Postgres, and GBrain adds a Bun runtime, a container and an MCP hop.
- Against it:
  - GBrain is built for exactly this job: Markdown in git as the source of truth, with hybrid search, chunking and a typed link graph built without an LLM, on Postgres and pgvector.
  - Its published evals show hybrid search beating pure vector search (Recall@5 95% vs 83%).
  - Rebuilding that is not free.
- **Recommendation:**
  - Keep GBrain.
  - Have it use Jess's Postgres (its own schema) rather than a separate store, if its setup allows that.
  - In the brain spike, compare its answers with a plain Postgres full-text plus pgvector baseline on the imported Hermes vault.
  - Drop it only if the baseline is close.
- Its fast release pace and the skills we don't use are the real costs. Pin its version and keep calling it only through the brain interface.

**15. Make the skills lifecycle lighter.** *(Nod, OpenClaw; Hermes favours strict gating)*
- Requiring draft → tested → active with evals for *every* skill means writing evals for notes like "how to download a statement". Hermes shows that with no gate at all, nothing stops a bad skill, so some gate is needed.
- **Proposal, tiered by risk:**
  - **Scripts:** pytest.
  - **Skills that drive effects or routines:** need passing evals before they become active.
  - **Other skills:** active when written, loaded as untrusted data, and marked stale after 2 failures (Nod).
  - **Anything from a tainted run:** quarantined (item 4).
- **Copy these mechanics:**
  - **Writing:** at most one change per review, by a run whose only tool is the skill tool.
  - **Lint limits (OpenClaw):** description ≤ 160 bytes and body ≤ 12 KB. Flag stacks of "never" lines, which are rules that belong in code.
  - **Versions and archiving:** keep 10 versions, and archive after 30 days unused.
  - **Protection:** pin and lock, and never archive a skill that a routine uses.
- **Copy Hermes's review prompt rules:** only facts grounded in the conversation, patch rather than create, read before write (enforced in the tool), and the "do not capture" list.

**16. Decision for the owner: keep `secrets` as its own container?**
- **The Nod agent's view:** it only protects against a compromised `jess` process, since tool code already runs in `sandbox`. Nod keeps its keys in the server process.
- **My view:** keep it.
  - `jess` parses outside content (MIME, PDFs, HTML), so a parser bug there is a realistic way in.
  - The passkey check that stops a compromised `jess` from granting itself more trust (§1.5) only means something if it runs in a separate process.
  - Item 6's proxy needs a credential holder outside the sandbox anyway.
- Write the reason into §1.2 either way.

### Smaller items

**Vault:**
- Use encryption that binds each value to its row (XChaCha20-Poly1305 via PyNaCl, or AES-GCM). Bind it to `(user, connection, secret id, kind)`, as Nod does, so that copying a value to another row in the database fails to decrypt.
- Check the key file's owner, mode and `O_NOFOLLOW`.
- Never generate a new master key when encrypted data already exists.

**Purchase mandate:** bind it, as Nod does, to:
- the card and card version, and the shop origin;
- the exact checkout page and the real origin of every card field, including iframes;
- the one submit control, and the amount and currency.

Never store the CVC.

**Approvals:**
- **Timeout:** 300 s, failing closed. Hermes found 60 s too short for taps on a phone.
- **Denial breaker:** stop and report after 3 denials.
- **Unattended runs:** deny at once.
- **Guard models:** an empty or unknown answer from any of them escalates.

**Sub-runs:** a fixed denylist on top of their grants. They never delegate, message you, sign in, pay or schedule. (Nod and Hermes both do this.)

**Untrusted text:**
- Wrap it in markers with random ids.
- Neutralise forged closing markers and look-alike characters, and strip models' special tokens.

**Conditions:** give them up to 16 KB of saved state (`{fire, state}`), so "page changed" compares against the last value with no model call.

**Standing grants for scripts:** bind them to the script's hash plus an arguments pattern.

**Prompt cache:**
- Add an explicit boundary marker.
- Add a test that the stable prefix is byte-identical across turns.

**`jess doctor --security`,** run at startup and in CI, checks:
- egress policies and that no tokens sit in container environments;
- vault file permissions;
- the bucket lock and that there's no expiry rule;
- the send probe;
- that Syncthing shares only `brain/`;
- that the tailnet is the only listener.

**Invariant tests in §1.17:** a run cannot:
- create or settle an approval grant;
- raise its own budget or resume a job stopped by the budget;
- change its own routine's model or schedule;
- write the working agreement.

**Principle for features §2:** no security setting defaults to the insecure option. Hermes's egress proxy, Docker backend, write staging and skill scanner are all off by default.

## 3. Where the reports disagree, and the call made here

| Question | Views | Recommendation |
|---|---|---|
| Can the checker approve? | Hermes: keep "block, never approve", as its guard is designed. Nod: let it approve with a cited source | Nod's approach. Its approval comes from code checking a cited quote of your words, not from the model's own judgment |
| Skills gating | Hermes: keep the strict gate. Nod, OpenClaw: lighter | Tiered by risk (item 15) |
| `secrets` container | Nod: merge it into `jess`. The others didn't raise it | Keep it, and write down why (item 16) |

## 4. Corrections to the docs-based research

| Doc | Said | Code shows |
|---|---|---|
| nod.md | Runs in "a private virtual machine" | Docker containers. The sandbox can reach the whole public internet |
| nod.md | The permission check is a reviewer that can make mistakes | It is the approver: Jev's 25 questions plus a trained tree, and code checks the source it cites |
| nod.md | Memory "learns only from your messages" | Confirmed. A curator does it, with a quote check for inferred facts and a 10-minute delay |
| hermes.md | Smart approvals rate every action's risk | The guard sees only shell commands the regexes already flagged. Unattended runs allow anything not flagged |
| hermes.md | The background review "proposes or stages" skill patches | It writes skills directly. Staging is off by default |
| hermes.md | `--max-budget-usd` might exist | It doesn't. There's no spend cap in core |
| hermes.md | Docker: all capabilities dropped | Three are added back, and network is on by default |
| openclaw.md | Approvals don't reach chat channels | Exec approvals are forwarded to Telegram, Slack and web push, for approvers only |
| openclaw.md | Secrets not covered | Stored in plain text |
| openclaw.md | Goals: blocked after 3 repeats; budget | The 3-repeat rule is only in the prompt. The agent can resume its own goal and reset the budget |
| openclaw.md | Skill Workshop changes are announced | Announcements are off by default. Mode is `auto` |
