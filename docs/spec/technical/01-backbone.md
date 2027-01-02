# Jess — Technical spec §1: Backbone (agreed)

Part of the technical spec; see [00-overview.md](00-overview.md) for the file map and glossary. `§n` = technical spec section; [features §n] and [user-c §n] are explained in the [spec README](../README.md).

## 1. Backbone (agreed)

### 1.1 Instances, users and spaces
- **One instance per user.** Each person runs their own stack (database, vault, brain, sandbox) from the same image. Self-hosted almost always.
- **Groundwork for multi-user later:** a `users` table (one row today); every row belongs to a user; Postgres row-level security by user. Multi-user later means more rows plus proper login, not a schema rewrite.
- **Spaces are a tag** (`space_id`) on items, connections, windows, trust rules and allowances: they decide which accounts and rules apply (usually Work and Personal). They are not walls: briefings, planning, search and the brain see everything [features §4].
- **Confidentiality is enforced on what goes out**, not on what Jess can see (§1.5).

### 1.2 Containers
Seven containers, all started by Docker Compose. Nothing is spawned at runtime. **Containers hold no data of their own:** everything that matters lives in folders on the VPS disk that containers mount (§1.13).

| Container | Holds | Can reach |
|---|---|---|
| `jess` | API and worker (two processes, one image). Chat turns, agent loops, time engine, solver, checker, readers | `postgres`, `secrets`, `sandbox`, `brain` |
| `postgres` | The database engine | Only `jess` |
| `backups` | wal-g: the database's nightly full backup (§2.8, D72). As PostgreSQL's superuser, it lets `jess` close the file of changes in use (D186) | Nothing: no network, `postgres` through its socket |
| `secrets` | The vault (encrypted store) and the broker: every token and key (§6.1) | Google, MCP servers, OpenRouter, the APIs you connect (§5.8), `whatsapp-bridge`, the heartbeat service, public DNS and the domain registries (D151) |
| `egress` | Proxy for all sandbox traffic, with per-run policy and placeholder swapping (§1.4) | `secrets` (what each run may reach, and the keys' values) and the web |
| `sandbox` | All tool execution: bash, git, downloads, Jess-written scripts, Playwright | Only `egress` |
| `brain` | GBrain: the search index of the brain, over `data/`, read-only (§6.2) | Only `jess`, for embeddings; reached only by `jess` |

**On the host, outside Docker:**
- the **host updater** (Python script on a systemd timer, §1.10), which also runs restores (§2.8), permission checks (§1.14) and the security self-check (§1.18);

Optional, started only once you set up the home route: `home-exit`, a Tailscale container that sends home-route traffic out through your home computer, and `egress-home`, the route's own proxy, which alone reaches it (§5.5). Optional later: `claude-bridge` / `codex-bridge` containers (§4.3). `whatsapp-bridge`, the WhatsApp connection on your own server, reached only by `secrets` (§5.7).

- Postgres is separate for operations (independent upgrades, health check, clean dumps), not as a security boundary.
- Containers talk over plain HTTP on separate Docker networks. `jess` authenticates to `secrets` with a service credential. Sandbox runs get a short-lived per-run credential.

**Why these boundaries (compared with Hermes, which runs agent, tools and tokens in one container [user-c §9]):**
1. Tokens never sit where tool code runs.
2. Each run gets only its own files and its own network policy.
3. **`secrets` stays separate from `jess`** (nod keeps its vault inside its main server; the code review considered merging): `jess` parses outside content (MIME, PDFs, HTML), so a parser bug there is a realistic way in; the passkey check on spending (§1.5) only means something in a separate process; and placeholder swapping (§1.4) needs a credential holder outside the sandbox anyway.

### 1.3 The run model
**Rule: every run gets at most two of private data, untrusted content, and a way to send data out** (the "lethal trifecta").

| Run | Private data | Untrusted content | Way out | Where |
|---|---|---|---|---|
| Reader (email, document) | yes | yes | no: no tools, no network; code fetched the content through `secrets` | model call from the `jess` worker |
| Import analysis and rewrites (§4.8) | yes (the export) | yes | no: read-only file tools over the export, network policy `none`, no effects | `sandbox` |
| Web researcher | no: gets only a question written by core | yes | yes: Jess's own search and pages through `egress`, any other search through `secrets`, and only addresses it was given (§5.4) | loop in `jess`, searches and pages in `sandbox` |
| Code doer | yes | no: approved arguments only | one action | `jess`, one call through `secrets` |
| LLM doer (e.g. browser checkout) | yes | no: approved arguments only | one tool | `sandbox` |
| Script (§4.6) | through Jess's tools, under its grants | when what it reads has some: no text can change what it does | only services you allowed; any public address when it has none of Jess's tools (D167) | `sandbox`, its calls in `jess` |
| Another agent's chat (§1.20) | yes, of its key's spaces | yes, unless its key is trusted | through Jess's tools; a card for each effect no rule allows, as nothing in it is your word | loop in `jess` API |
| Chat | yes | no, unless you bring outside content in | through Jess's tools under trust rules; once tainted, unseen only to recipients you allowed by name | loop in `jess` API |

- **Readers return typed schemas.** Enums, dates, amounts, validated addresses and IDs can be acted on by code. Free-text fields are tainted and shown to you or stored as "claimed by source X" [features §16].
- **Taint spreads and only tightens.** Items from reader output keep origin = external. Any run that reads tainted text becomes tainted, and so does its chat. Learning from a tainted run (skill, script or fact changes) only produces drafts (§4.6).
- **What a tainted run may do (D120).** It keeps its tools and what it may change in Jess with an undo. The one limit, in code: an effect that reaches someone runs without a card only when a trust rule names every recipient; any wider rule counts as "ask". Things to do found in the outside text itself are proposals, except new ones of a kind you allowed by your own answer (D134). This is how the way out of "two of three" is closed for a chat: private data can only go, unseen, to someone you named.
- **Chat and the web:** chat doesn't read web pages itself. It delegates to a researcher sub-run and gets back a typed report, plus text shown to you. A reader's report, others' event titles and what you paste taint the chat.
- **Untrusted sources, listed.** Every one of these is untrusted content, and reading it taints the run:
  - email bodies, subjects and attachments (except mail you wrote yourself);
  - calendar event titles, descriptions and invite text written by other people;
  - Drive and other files shared with you by others;
  - results from MCP connectors marked *mixed / outside content* (§5.2);
  - Slack, WhatsApp, LinkedIn and chat messages from other people;
  - what another agent of yours writes with a key, unless you declared that key trusted (§1.20);
  - web pages and search results;
  - ingested sources and their segments (§2.9);
  - what you paste, a picture you add and what another app shares (§1.16);
  - imports from other assistants and tools (§4.8);
  - sandbox output of anything that fetched outside content;
  - brain pages or facts recorded as "claimed by" an outside source;
  - **any new tool or connector, until it is explicitly declared trusted** in code (default untrusted).
- **Untrusted text shown to a model** (readers, the injection classifier, a tainted chat) is wrapped in markers with a random id per run; forged markers, look-alike characters and models' special tokens inside the content are neutralised. This is a hint to the model, not the boundary: the boundary is taint, grants and approvals.

### 1.4 Tool grants
Granted per run, checked three times:
1. **Offered:** code builds the run's tool list from its job type; that list is all the model sees.
2. **Executed:** every tool call goes through `jess`'s executor, which rejects anything outside the grant.
3. **Network:** `egress` applies the run's policy: `none` (no network at all), `named` (only the hosts listed for this run, with placeholders for their keys), or `external` (open web, no tokens, and none of Jess's tools). Google and what else Jess holds are never reached this way: code in the sandbox calls Jess's tools, over the connection `jess` opened to run it, and the executor checks each call (D166). An `external` run also has a **route**: `direct` (from the VPS) or `home` (through a second proxy, whose only way out is `home-exit`, §5.5). The second proxy checks the run's token and hosts like the first, but not the address a name resolves to: Tailscale's rule does that part (D191).

- **Sub-runs have a fixed denylist on top of their grant:** a sub-run can never start further sub-runs, message you or post anywhere, sign in, pay, or create or change routines and schedules (nod, Hermes). Only the parent run can.
- **Credentials for sandbox code: placeholders, not keys.** A script that calls an authenticated API gets a sealed placeholder in its environment, never the real value. `egress` swaps the placeholder for the real secret (resolved through `secrets`) in headers and URLs **only when the destination is one of that secret's allowed hosts** (recorded in the secret inventory, §6.1); otherwise the request is refused. A run given a key reaches only hosts of that key's list: `secrets` refuses any other (D174). A request to one of them without its right placeholder is refused; placeholders stop working when the run ends. Every swap is logged as a secret use. The proxy is iron-proxy (D169): each run has a signed token, and `secrets` answers what that token may reach, for a second at most, so ending a run closes its way out.
- **SSRF guard in `egress`**, on the address a name resolves to: private, loopback, link-local and cloud-metadata addresses are always refused; the sandbox can't change its proxy or CA settings. The home route has no such guard of Jess's own (§5.5, D191).

### 1.5 Effects, credentials, confidentiality and the checker
- **`secrets` holds every credential, not the logic.** The MCP client lives in `jess`. Its HTTP requests go through `secrets`, which injects the token, refreshes it, and checks the tool name (for a REST API such as Google's, the method and address) against the connection's allowlist. Google and OpenRouter go the same way, web search included. MCP servers that run locally (stdio) run in the sandbox, with placeholders for their keys (§5.2).
- **A gateway to many services is an ordinary connection.** Its connect card says that sign-ins and traffic go through a third party; you decide.
- **Token scopes follow your choice, not a product rule.** When connecting mail, you choose in plain words: drafts only (the default), or drafts and sending. Jess requests the narrowest scopes available for that choice (§5.1).
- **Send probe:** at connect time, Jess tests whether the token can send, by the scopes granted and two calls that can't send anything: `drafts.send` with a draft that doesn't exist, and `messages.send` with no content. A refusal for lack of scope means it can't; a 400 or 404 means it can; anything else is "not verified". If you chose drafts only and it can, Jess says so; the broker blocks sending either way.
- **The broker enforces the trust ladder on effects.** A send (or any effect) needs either a single-use **approval grant** (minted when you tap Approve, bound to the exact action, e.g. the message hash) or a standing policy you set (e.g. "tell me after" for emails to one person). So with sending enabled, a tricked run still can't send without a grant or a matching policy.
- **One ladder for everything** [features §9]: chat requests, routines and background work all go through the same trust rules. Code sorts each action by whether it reaches someone else or can't be undone: if so it asks, unless a rule allows it, also when you asked for it in words (no "covered by your words" approval, nod's model). If it affects only you and can be undone, a run that answers your message does it at once, and any other run asks unless a rule allows it (D119).
- **Spending needs your passkey**, which `secrets` verifies for the exact purchase (D118). Other approvals and trust rules are a tap, which no run can make. The limit of this: it stops a tricked run, not someone who has taken over the `jess` container, who could forge a tap.
- **Approval grants are checked against the current target.** A grant for an action on something that already exists (a calendar event, a Gmail draft, a connected account) records the target's version (etag or content hash) at approval time. Just before executing, the doer re-reads the target; if it changed, nothing runs and a new card is shown. Sends are covered by the grant's message hash.
- **Declines are final in code.** A plain "no" on a card records a decline for that action and its target (thread, event, recipient). Only a run that answers a message you wrote after the decline can create a new card for the same action and target; a routine's or a background run never can. Other actions on that target, and the same action on others, are untouched; the run continues without the action or ends as "stopped because you declined…". A decline answered with a reason or correction is a new instruction, and the revised action gets a new card [features §9].
- **Confidentiality check on everything going out** [features §18]. Private data is confidential by default; nothing is marked.
  - **Provenance:** every run records which items, brain pages, mail threads and files were loaded into its context (`run_sources`). A draft or outgoing payload carries the sources of the run that produced it.
  - **Allowed for a recipient:** what you wrote for this message; the thread it answers; items, notes and files belonging to the same project, the same person or organisation (via the brain's links); public information. A mail thread belongs to the people and organisations in it, and to the project of any item linked to it (D150).
  - **Anything else** (another client's project, personal notes in a work email, a different person's thread) is **flagged on the approval card** ("Uses notes from Project A, a different client") and the effect **requires your yes, whatever its trust level**.
  - **Core facts** (§4.5) are no cause for a warning by having been read, as every run reads them (D139). The text itself is compared with them by the `classifier` role: one that gives away something from them you didn't ask to share is a warning that names it. No answer is a warning too.
  - **It checks free text a run wrote that reaches someone else.** An action with only dates, times or choices carries no text and isn't checked.
  - Applies to every outbound channel: email, Slack, shared documents and forms filled by the browser. Web searches aren't checked and never ask (D180): what limits the web is which addresses may be opened (§5.4).
  - The sending account follows the item's space (personal items from personal Gmail).
- **Order of the checks on an effect, all in code but the last:** declines, then trust rules with the rule on tainted runs, then confidentiality, then the recipient check. Each can turn it into a card or refuse it. An effect still allowed to run without a card, and that reaches someone else, goes to the checker: a cheap decision model that can turn it into a card, never approve (D121). Details in §4.4.
- **Recipient check on everything going out** (D133) [features §18]: mail, calendar guests, shares, messages and payees. Code runs it on the final action, whether or not a card is shown, and stores typed findings with it; each is a large warning or a plain line.
  - **Known:** the address or handle is confirmed for the person or organisation the request names (`people`, `organisations`, §2.2). An address read from outside content is stored as `claimed` with its source, and only your confirmation makes it known, or a message you sent to it yourself, not through Jess, unless it is within the small edit distance below of another known one (D146).
  - **Large warning, against what is known:** the person named has other addresses and this isn't one; the address or domain is within a small edit distance of a known one, or looks the same once look-alike characters are folded; the thread's `Reply-To` differs from its `From` in domain; a payee's account differs from the one confirmed.
  - **Large warning, from the address alone:** a free mailbox where the organisation has a known domain; mixed scripts in the domain; a domain without mail records, or registered in the last 30 days (DNS and the public registration data, asked for the registrable part of the domain only, never the full address or a name under it, D151). A lookup that fails says "couldn't check", never "fine".
  - **What code can't judge**, for an address not confirmed yet, goes to the `classifier` role (§4.4): does it plausibly belong to this person at this company? It can add a warning, never remove one.
  - **Effect:** a large warning needs an approval grant whatever trust rule matches, and the grant records the findings shown. A first-time address with no finding is a plain line, and follows the ladder.
- **Side-effect journal:** every effect is logged with an idempotency key before it runs. An interrupted effect is never re-run automatically: an effect still marked running at startup becomes `uncertain`, and Jess tells you to check rather than trying again.
- **Turn fencing:** every run holds a lease with a monotonic **fence token**; every write and effect carries it, and `jess` and `secrets` refuse any whose token is no longer current. Stop or an expired lease invalidates the token, so writes already on their way are refused (nod). `secrets` can't read the database, so `jess` tells it which runs are revoked, and it refuses their writes.

### 1.6 Sandbox
- One container. Dependencies (Playwright, git, common Python packages, what makes and renders office files, §4.9) are baked into the image; a run can `pip install` into its own space (when its network policy allows), and frequent installs move into the image.
- **Container hardening** (Compose): read-only root filesystem, all capabilities dropped, `no-new-privileges`, a seccomp and an AppArmor profile of our own (never `unconfined`; Docker's own refuse the namespaces and mounts bubblewrap needs, D169), the host tools loading the second, pids, memory and CPU limits, size-bounded tmpfs. A validate step at startup refuses to run the sandbox with weaker settings (OpenClaw's defaults when its sandbox is on).
- **Per-run isolation inside the container:** each run is started in its own namespaces with **bubblewrap**: its own process, mount and network namespaces, a read-only view of the base system, its own per-run folders on a tmpfs (deleted at run end), resource limits, a user namespace of its own (a Unix user for each run would take a privilege the container doesn't have), and its own proxy credential carrying its network policy. Runs can't see each other's processes or files. Spawning a container per run is not used, because it would give `jess` the Docker socket.
- **A run's memory limit** covers the memory its processes map: the kernel holds each process, and the service all of them together. Shared memory a program wrote then let go of, and what waits in sockets and pipes, are held by the container's limit alone, so a run can make the kernel end another (D185). A run's files are in memory too: they count toward the container's limit, under a size limit of their own for each folder.
- **Empty environment:** every run starts with an allowlisted environment (PATH, locale, its proxy settings, its placeholders), never inherited variables. Hermes's blocklist approach lets secrets with unknown names through.
- The container restarts nightly to clear leftovers.

### 1.7 Workspaces
- Owned by `jess`, on a `workspaces` folder only `jess` mounts. One folder per task that needs one.
- Streamed into the sandbox at run start; changes streamed back at the end. A run never sees another task's workspace.
- Quotas: per workspace (64 MB, at most doubled, as a run holds its files in memory, §1.6; repos shallow-cloned by default) and total (2 GB). Above either, Jess asks: for more room, or before creating new ones.
- Cleanup: deleted when the task closes or after N days idle (e.g. 14), by a nightly script. Anything worth keeping goes to the project's files area or the brain first.

### 1.8 Concurrency
- **Chat never waits.** Chat turns run directly in the API process as async tasks, not through the job queue. Any number of threads at once; limits are only the budget cap and provider rate limits.
- **Background work** goes through the job queue with a worker concurrency cap (e.g. 4 agent loops at once; scripts and the solver are cheap and don't count).
- **Sandbox** is the heavy resource: background work gets a capped share (e.g. 2 runs); chat-initiated runs come first and can always start.
- **Long work from chat** becomes a background job linked to the thread, which stays responsive and posts the result.
- **Waiting for you never holds a worker.** A background run that needs an approval or an answer stores its state, parks the decision card and ends; a new run resumes from the stored state when you answer (§4.1).
- Queue priority: chat → scheduled routines → background (the work Jess took, slow-burn prep).
- **Jess's own tasks:** a task owned by Jess has one run at a time, queued in the transaction that makes it Jess's, and again when what it waited for is there. It starts when no limit, pause or wait holds it. Each run ends as `done`, `progress`, `needs_you`, `waiting` (on someone else) or `failed`, with what it made on the task. A run that made progress is followed by another only while each one gets further, and by three at most before it asks or gives the task back.
- Per-container CPU and memory limits in Compose.

### 1.9 Access and login
- **Tailnet only** for now (Tailscale on each device); HTTPS from Tailscale.
- **The installer reviews the server first.** It reuses the Docker and Tailscale it finds, then lists what may have been forgotten: public SSH, firewall, automatic security updates, clock sync, swap, low memory or disk. It offers to fix each one and changes nothing without your yes. SSH is closed to the internet only after you confirm that access over Tailscale works. Other software can share the server.
- **Passkeys** (WebAuthn) for the app, required even on the tailnet. `jess setup-code`, run on the server, prints a one-time code to register a passkey (valid 15 minutes, single use, locked after five wrong tries); the installer runs it at the end. The same command is the way back in after losing every passkey, or after Jess's address changes, which stops existing passkeys from working. There are no recovery codes (D54). Jess stores only the public half of a passkey. You sign in once per device; a session ends after 90 days without use, and Settings lists devices, each named by its browser and, where the browser gives it, its model, with Sign out, and passkeys, each with Remove. Removing a passkey also signs out the devices that used it; the last one can't be removed. Sessions are httpOnly cookies (SameSite=Strict, plus a CSRF header on writes).
- **What only you may start** (going back to a time, §2.8) needs a fresh answer from any passkey that signs in, for that change only: one question, one answer, within five minutes. `jess` checks it, and the host acts only on the approval `secrets` then writes in `vault/`. The risk accepted: a compromised `jess` can start a going back, which can be undone for 7 days (D175).
- **Adding a passkey while signed in** needs a fresh answer from one you already have: an open session isn't enough. A setup code is the way in when none is left (D175).
- **Slack** is linked once by your Slack user ID; Socket Mode (outbound connection).
- **No inbound webhooks needed:** Gmail and Calendar by polling with history and sync tokens; Web Push is outbound. OAuth redirects go to the tailnet HTTPS address (`ts.net`), tested on 23/12/26. Real webhooks later (e.g. a payment provider): Tailscale Funnel for that one path.

### 1.10 Updates and rollback
- The owner starts a release by hand on `main`, for a commit whose CI passed, and approves it; it builds one signed image to GHCR, for Intel/AMD and ARM, then creates the version tag. Only the owner releases; merging never does. Setting: **auto** (default) or **ask**.
- The host updater, in the update window (nightly by default), first pulls the new image and checks its signature (only images built by this repository's release workflow are accepted). Then:
  1. `POST /admin/drain` on `jess` (host-only, updater token): no new background jobs; chat stays up until step 3.
  2. Poll `/admin/drain-status` until no jobs run, or a timeout (e.g. 10 min). Jobs still running are cancelled cleanly and marked interrupted.
  3. Stop accepting writes (the app stays readable), then snapshot everything an update can change: `pg_dump`, the vault (still encrypted), `config/` without the master key, the data repo's current commit, and the current image digest. The dump is checked to be readable. If any part fails, or there isn't enough free disk space, the update stops here and Jess resumes.
  4. `docker compose up`, health check (API up, worker tick, `secrets` reachable, one read-only Google call if Google is connected, security self-check §1.18). The pause lasts until the updater confirms the release is healthy: no background jobs and no writes. A self-check failure counts only if that check passed before the update.
  5. On failure: the previous image and always the snapshot (D40). A release that failed isn't tried again.
  6. On success, the updater lifts the pause. One line in Activity either way.
- **The Compose file and host tools ship inside the image** and are installed and rolled back with it, so the three always match. Each version of the host tools installs into its own folder; the previous one stays until the new release is healthy.
- **If the rollback fails too**, Jess stays stopped and keeps the snapshot; `jess status` says what happened and how to recover.
- **Cleanup** after each healthy update: the current and previous images and the last 3 snapshots stay; older ones and failed releases are deleted. Only Jess's own images are touched. Container logs have a size limit.
- **When:** nightly by default; a setting checks more often, and `jess update` installs the latest release at once.
- **Releasing:** a "Release" workflow picks the next version, writes the notes and waits for the owner's approval. In practice only that workflow creates version tags, once the owner approved the run; existing ones can't be moved or deleted. An installable release is the signed image, not the tag (D41, D60).
- **In ask mode**, a card offers "Install it tonight" and "Skip this version". A yes is for that version only, installed in the next update window. A skipped version isn't offered again; the next one is. `jess update` installs at once without asking. If Jess is down and can't ask, nothing installs by itself. The yes names the verified image, and the card shows the release notes that image carries (D59).
- **Migrations are expand/contract** (add first, remove one release later), so the previous image runs on the migrated database and you can go back by hand later without losing data. **This starts at 1.0** (D42); before that, going back means restoring a snapshot. Migrations are tested up and down from the first one.
- **PostgreSQL:** minor versions ship with Jess releases; a major upgrade is never automatic.
- Chat is down from the snapshot until the pause is lifted; the app shows "updating, back shortly".

### 1.11 Stack
- **Backend:** Python (3.14 for now, D91), FastAPI, Postgres, procrastinate (Postgres job queue), SQLAlchemy 2 + Alembic, Pydantic v2, uv, ruff, pytest. Built from the owner's updated FastAPI template (see Bootstrap). Conventions: the [backend guide](../../guides/backend.md).
- **Front end:** React + Vite PWA, desktop first, installable on the phone, Web Push. No Expo, no app stores. Known limit: iOS push only once added to the home screen. Details in §1.16. TypeScript, pnpm, Tailwind v4, TanStack Router and Query, ESLint and Prettier, Vitest with Testing Library; dialogs and menus use the browser's own `<dialog>` and popover (D51). Markdown is parsed by `mdast-util-from-markdown` with its GitHub extension (D211). The API serves the built app from the same image; in development, Vite serves it and proxies the API.
- **AI:** Pydantic AI (v2) as the agent library under Jess's own harness; OpenRouter for models by default, through `secrets` (§4).
- **Solver:** Google OR-Tools CP-SAT (§3.6).
- **Sound:** PyAV, which reads and cuts the recordings (§6.3, D114).
- **Files you add** (§2.9, D152), read only in the confined process: **pypdf** (Python, BSD) for a PDF's text; **PDFium** through **pypdfium2** (C++, BSD and Apache) to draw the pages that have none, for the vision role, since no Python package draws a page; **openpyxl** (Python, MIT) for Excel, whose dates, numbers and shared texts are more than plain XML. Word, PowerPoint, HTML, CSV and saved emails are read with Python's standard library.
- **Vault:** an encrypted store inside `secrets`, using a standard library (§6.1). **Brain index:** GBrain (§6.2).
- **Sandbox isolation:** bubblewrap inside the `sandbox` container (§1.6).
- **Database access:** plain SQLAlchemy sessions with one transaction per request or job, and psycopg as the only driver. Two accounts: the owner, used only by migrations, and a restricted one for the app, so row-level security applies to it (§2.1). Migrations run as their own step before the app starts.
- **Repository layout:** `jess/` (API and worker), `shared/` (settings and logging), `host/` (host tools), `web/` (the PWA), and one folder per later container. `secrets` never imports `jess`.
- **Servers supported:** Ubuntu LTS and Debian stable, on Intel/AMD and ARM.
- **Jobs and data commit together:** a job is queued in the same transaction as the change that needs it.
- **Host tools** run on Linux only, with uv and locked dependencies, and install with one `uvx` command. Their decisions are separate from their Docker calls, so most of them is tested without Docker; tests that need it run in GitHub Actions.
- **Scripts:** all host and tooling scripts (updater, restore, install, permission checks) are Python, not bash; no Make.
- **Not used:** Temporal, Redis, Kubernetes, Supabase, a separate vault product (OpenBao, Infisical), WebSockets.

### 1.12 Compared with nod
Based on [nod.md](../../research/nod.md) (including its source code review).
- Same shape: core process, workspace sandbox, provider keys outside the sandbox, password forms the model can't read, memory only from the user's own messages, a separate permission check, never re-running an interrupted action, re-checking an action's target before running it, fenced writes.
- Same vault approach: nod keeps an encrypted vault inside its server, which holds the keys and decrypts values; the model, workspace and browser never see them, and there's no separate key service. Jess does the same inside `secrets`, which additionally is its own container, separate from the agent (§1.2).
- Different on approvals: nod's checker can approve an action when your own words cover it; Jess keeps one trust ladder and a checker that only blocks (§1.5).
- Jess adds: tokens in your own vault (nod connects apps through Composio), code rules before the model check, per-run network policy (nod's sandbox reaches the whole public internet), tool-less readers with taint tracking, a provenance-based confidentiality check on outbound content, scopes chosen by the user and approval grants checked by the broker.
- nod has a separate browser container; Jess runs Playwright inside the single sandbox under the same per-run isolation.

### 1.13 What lives on the VPS disk
Containers can be replaced at any time; these folders are the instance. All under one root (e.g. `/srv/jess/`).

| Folder | What | Version history | Backed up off-site |
|---|---|---|---|
| `db/` | Postgres data: items, plans, decisions, Activity, ledger, purchases, trust rules, settings, and the **secret inventory** (§6.1) | Point-in-time via WAL (§2.8) | Yes |
| `vault/` | The vault's encrypted store: tokens, keys, website logins. Beside it, the heartbeat's addresses (§1.15) and, for a moment, what `secrets` asks of the host: going back to a time (§2.8), the home route on or off (§5.5) | Nightly snapshots | Yes, the store still encrypted with the vault master key |
| `data/` | **One git repo** with `brain/` (knowledge), `skills/` (prose skills and the script library, §4.6), `files/` (project files areas [features §15]), `theme/` (the user's theme, §1.19) and `writing/` (how you write, §5.1) | Git | Yes |
| `sources/` | Raw copies of outside sources kept as snapshots (§2.9), stored by content hash; not in git, not indexed by GBrain | None needed: files never change, new ones are added | Yes |
| `captures/` | The recordings and pictures you add, until they are read (§1.16) | None | No (temporary) |
| `imports/` | What you brought to be imported, one folder each, deleted 30 days after your last answer (§4.8) | None | No (temporary) |
| `workspaces/` | Temporary per-task working folders | None | No (temporary) |
| `index/` | GBrain's search index | None | No (rebuilt from `brain/`) |
| `backups/` | Local backup tier (§2.8) | n/a | Is the source of the off-site copy |
| `config/` | Compose file, `.env`, settings; the vault master key (root-only file) | n/a | **Never.** The master key is only on the VPS and in your recovery kit |
| `recovery-kit.txt` | The recovery kit as last written by `jess recovery-kit` (§2.8); root-only, in no snapshot | n/a | **Never** |
| `state/` | `home-exit/`: what makes `home-exit` a device of your tailnet (§5.5) | None | No: on a new server, the home route is set up again with a new key |
| `updates/` | The host updater's state and its pre-update snapshots (§1.10); root-only | The last 3 snapshots | No |

- **Adding a space needs no setup:** it's a row in the database. Its skills or rules, if any are limited to it, are tagged; everything else is shared.
- **Skills are not part of the brain.** The brain is knowledge (what Jess knows); skills and scripts are procedures (how Jess works) [features §16–17]. Separate folders of the same repo, with separate lifecycles and review rules; commits are tagged (`brain:`, `skill:`, `script:`, `files:`, `theme:`, `writing:`; `data:` for the whole repository, such as going back to a time) so each history can be filtered.
- If data ever has to be erased completely (e.g. after a contract), Jess deletes it and rewrites the repo history on request; rare, not a design driver.

### 1.14 File ownership on the host
Problem seen with Hermes: files written by a container appear owned by the container's internal user ID, so the person who owns the folder can't read or edit them.

- **One host user, `jess`, owns `/srv/jess/`.** The install script creates it and writes its UID and GID to `config/.env`.
- **Everything that writes shared folders runs as that UID:GID:** the `jess` and `secrets` containers, and `brain` for its index (`user:` in Compose, from `.env`). Images are built to run under any UID: no user hard-coded in the image, `HOME` and caches pointed at writable paths.
- **Humans get access through the group.** Your own login user joins the `jess` group. Shared folders (`data/`, `backups/`, `captures/`, `sources/`, `imports/`, `workspaces/`) have the setgid bit, so new files inherit the group, and processes run with umask `002`, so files are group-readable and group-writable. The vault master key, `vault/` and `state/home-exit/` stay owner-only.
- **Sandbox runs never write host files.** They write only to per-run folders inside the `sandbox` container; `jess` copies results back into `workspaces/` as itself. Only `jess`, `secrets` and `brain` mount host folders (`brain`: `index/`, and `data/` read-only), beside the proxy's public certificate, which `sandbox` reads, `state/home-exit/`, which `home-exit` alone mounts, and for the database, `postgres` and `backups` (§2.8).
- **`db/` stays owned by the Postgres image's user.** Nobody needs to open those files directly; you reach the data through Jess or `psql`. `backups/db/` is written by that user too (wal-g), and read by the `jess` group.
- **Checks:** the host updater verifies owner, group and mode of the shared folders at every start and repairs them, logging a warning in Activity when it had to. CI has a test that writes a file from each container and asserts it comes out owned by `jess` and group-readable (§1.17).

### 1.15 Outside heartbeat
Jess can't tell you it's down if it's down.
- An outside monitoring service (healthchecks.io by default; free tier is enough) holds two checks:
  - **Jess alive:** the worker pings every 5 minutes, **only if** its own checks pass (worker ticking, Postgres answering, `secrets` answering).
  - **Backups:** the off-site copy job pings after each successful copy.
- A missed ping makes the service alert you directly (email, or Telegram / Slack if you set it up there), without going through Jess.
- The ping addresses are plain settings, not secrets (D82): typed and shown in Settings → Backups. Pings go out through `secrets`, which keeps the addresses in a file of its own beside the vault, with when each ping last arrived, backed up with it. `jess` asks for a ping and never says where it goes. Addresses are HTTPS only, no redirect is followed, and they are saved once a test ping reached each. Pings aren't in Activity. Setup is part of onboarding's backups step (optional, recommended).

### 1.16 API and front end
- **REST plus Server-Sent Events, no WebSockets.**
  - All writes are plain POSTs/PATCHes, each with an idempotency key, except the one that relays a secret's value (D66) and the one that reads aloud, which changes nothing (D176).
  - **Chat turns stream over SSE.** Each turn is a run on the server; the stream replays its event log (`run_events`), so reconnecting (with `Last-Event-ID`) loses nothing. Closing the tab doesn't stop a turn; reopening the chat shows where it got to.
  - **One events stream per open app** carries live updates: new decision cards, item and plan changes, run status, notifications shown in the app.
- **Typed client:** the FastAPI OpenAPI schema generates the TypeScript client; TanStack Query handles caching and refetching.
- **Decision cards are typed JSON:** one schema per template (choose, approve, confirm, fill in), rendered by fixed React components. Slack renders the same schemas as Block Kit messages.
- **One-tap answers [features §9b]:** each answer is its own POST with an idempotency key; Undo is a change-set undo (§2.7). Offline, answers queue in IndexedDB and go when back online; an approval that has changed or expired meanwhile is refused and asked again. An approved effect is stored with a `not_before` 10 seconds ahead; Undo cancels it before the doer claims it, and closing the app changes nothing. Answers that need Jess are gathered for a few seconds into one turn, on the server.
- **Formats:** the API sends ISO dates and plain numbers; one front-end formatter writes them with `Intl` and the browser's locale (`navigator.language`), or `en-<region>` when the override is set. The app sends its locale to the server, as it does its time zone. Dates inside text a model wrote are marked in the text and go through the same formatter (§4.2) and so do notifications, which the server formats.
- **Markdown** (D211): one parser gives one tree, from which come the elements shown, the words alone for a line of a list, and the words read aloud (§6.5). The elements are a fixed set built in React: HTML in a text is its characters, an image is a link to its address and never loads, and a link opens only an `http`, `https` or `mailto` address, or a page of the Brain. Text from outside sources is never parsed as Markdown.
- **Shortcuts:** stored per user as action → key, unique across all actions. Letters match `event.key`; digits match the physical digit row (`event.code`), so they need no Shift on AZERTY; layouts with no Latin letters fall back to the key's position.
- **Offline (service worker):** the app shell and the last-seen Today and Inbox are cached read-only. Captures (text and voice) and decision answers are queued and sent when back online. Nothing else works offline.
- **Captures** are written to IndexedDB before anything else, each with its own id, which is also its idempotency key, so a resend adds nothing twice. They are sent when the app opens, when the network returns, and by Background Sync where the browser has it. The server stores a line as a candidate item at once; sorting is a job. What was said with it and no longer exists, such as a project removed since, is left out: a capture is never refused for it. A file's type is read from its content, and it has a size limit.
- **Android** (D113): the manifest declares a share target (text, address, pictures) handled by the service worker, which queues what it receives as a capture marked as outside material, and two shortcuts, Add and Record. A share does nothing else: it can't answer, approve or start a chat.
- **Voice:** recorded in the browser and uploaded as a file; transcription happens on the server (§6.3). No live audio stream. The recording is saved to IndexedDB in pieces while you speak, so a closed app loses at most the last seconds, and the screen is kept on. It is deleted from the device once the server has it, and from the server once its text is stored. When transcription fails, the server keeps it and tries again.

### 1.17 CI and testing
Runs in fact. Strawman, to be adapted to what fact already provides.
- **Every PR:**
  - ruff, a type checker (pyright or mypy), pytest.
  - **Solver property tests** with Hypothesis: no collisions, never in the past, hard rules respected, priority beats stability; plus regression weeks from Hermes, summer-time, trip and time-off cases (§3.6).
  - **Migrations** applied and rolled back on a real Postgres service container; from 1.0, expand/contract checked (the previous release's tests run against the new schema).
  - **Security tests:** each kind of run gets exactly the grants and network policy of the trifecta table (§1.3); the broker refuses sends without a grant; egress policies hold; placeholders are swapped only for allowed hosts and fail closed otherwise; the confidentiality check flags a cross-client draft; a fake MCP server that changes a tool description gets that tool withheld (§5.2); sub-runs can't use denied tools (§1.4); the sandbox validate step refuses weaker settings (§1.6).
  - **Invariant tests**, one per rule no run may break, whatever its prompt or grants: a run can't create or settle an approval grant; can't raise its own budget or resume a run stopped by the budget; can't change its own routine's model, schedule or grants; can't write the working agreement or trust rules; can't write after its fence token is invalidated; can't re-propose a declined action to the same target without a new message from you.
  - **Prompt cache test:** the stable part of each job kind's context is byte-identical across turns (§4.5).
  - **File ownership test** (§1.14).
  - Front end: TypeScript check, Vitest.
  - Image build.
- **Nightly:**
  - **End-to-end:** the whole Compose stack against a fake Google (recorded responses) and a fake MCP server, with Playwright driving the PWA through capture → plan → decision → draft.
- **By hand:** the **model benchmark**, for Jess's developers (D122): a workflow, and the same script locally, that runs saved cases against the models given to it and writes a table of results and cost. Never at night, never required to merge, never on a user's server.
- **Release:** a versioned image to GHCR; the updater picks it up (§1.10).

### 1.18 Security self-check
- **`jess doctor --security`**, run by the host updater at every start and after every update, and in CI against the Compose file. It checks, among others:
  - each run kind's egress policy, and that no token or key sits in the environment of `jess`, `sandbox` or `brain`;
  - no Google token, client secret or key, nor a model's key, outside `secrets`: in an environment, in `config/`, in a file mounted in a container or in a recent log;
  - the broker's rules for calendars, guests and mail, tried in the `secrets` container (§5.1);
  - that the process that reads files can reach nothing (§2.9);
  - no setting that can send Google sign-ins elsewhere than to Google, or the OpenRouter key elsewhere than to OpenRouter, which only the end-to-end tests have (§1.17);
  - the sandbox hardening and per-run isolation settings (§1.6);
  - permissions of the vault, the master key file and the shared folders (§1.14, §6.1);
  - the send probe: a drafts-only Gmail token can't send (§1.5);
  - that the tailnet is the only listener (§1.9): Jess listening publicly is a failure, another program or SSH doing so is a warning;
  - when the home route is on: `home-exit` reachable only from the home route's proxy, Jess's own tailnet address not reachable through it, and its public IP different from the VPS's (§5.5). An address reached is a failure that names the step of the guide to follow again: Tailscale's rule is what holds here (D191).
- Failures go to Activity and notify as "a failure of something you depend on" [features §22]. A check that timed out is made once more, later in the same run. One that still can't be made counts as a failure for an update, but its card says that it couldn't be made, not that the server may be less protected.
- **No insecure defaults** [features §2]: every security setting ships in its safe position; a setting that weakens protection must be turned on explicitly, and the self-check reports it while it's on.

### 1.19 Themes
How a user's theme works [features §23]. What a theme can rely on is in [DESIGN.md](../../design/DESIGN.md), Themes.

- **Files:** `data/theme/draft/` and `data/theme/live/`, each with a `theme.css` and any other CSS, fonts and images beside it. Uploads and Jess write to `draft/`; Keep copies it over `live/`. Both are in the data repo (§1.13), so git keeps the history. A `theme_enabled` setting turns the theme on or off (off by default).
- **Loading:** the API serves the files as they are, to a signed-in session. The app adds one `<link>` to `theme.css` after its own styles; `@import` and relative URLs work as in any CSS. The service worker caches the live theme with the app shell.
- **The theme wins without tricks:** all of Jess's CSS, tokens and Tailwind's utilities included, is in cascade layers and the theme is in none, so any theme rule overrides Jess's, whatever its specificity. The exception is Jess's reduced-motion rule: it is `!important`, which a layer makes stronger, so the device's setting wins for CSS animations and transitions. The pencil's code checks the same setting itself.
- **Preview** loads `draft/` in the current tab only. A timer goes back to the previous state after 15 seconds unless Keep is pressed.
- **`?theme=off`** skips the `<link>` in that tab until it is closed.
- No validation, sanitizing or contrast check of the CSS (D50).
- **`theme.json`** (D61), optional, beside `theme.css`: a typed model with `name` (plain text, 1 to 24 characters, no `<`, `>` or line break), `logo` (an SVG, PNG or WebP file of the folder) and `icon` (a square PNG of at least 512 px of the folder), each a plain file name. It is the only JSON file a theme holds. An upload of it with an unknown key, a field that doesn't hold, a missing file or a path is refused with a reason; so is replacing a file it names with one that no longer fits, removing one, and a Keep whose `theme.json` doesn't hold. Read back, a field that no longer holds is Jess's own, so a theme edited by hand never breaks the app. A theme may hold SVG files: they are only ever images (an `<img>` or a CSS `url()`, where no script runs), and opened as a document they are sandboxed like any theme file.
- **One source for the name:** `jess.assistant.assistant_name` gives the live theme's name while the theme is on, else "Jess". Everything the backend says as the assistant takes the name from it: the manifest now, Web Push titles (§3.12) and the prompts that name the agent (§4.2) when they are built. The web app gets the same name, logo and icon with the theme (`GET /api/theme`), uses them only once the frame has started the theme, and its copy names the assistant only through them; a test fails on a hard-coded "Jess" in the app's copy outside the screens before sign-in.
- **Logo, title, manifest:** a custom logo is a plain `<img>` in place of Jess's, the same size, never inlined. The page's title is the name; its icon links are the theme's icon. The API serves the web app's manifest (`/api/manifest.webmanifest`) from the built app's, with the live theme's name and icon to a signed-in session and Jess's own to anyone else; the page fetches it with credentials, and the service worker caches it with the live theme. A preview changes the name and logo of its tab alone, never the installed app's icon.

### 1.20 Keys for your other agents
Other agents reach Jess's items through the API or an MCP server that `jess` serves over streamable HTTP, on the same commands (D130) [features §18b].
- **One key per agent**, made in Settings, shown once and stored as a hash. It has rights (`read`, `add`, `update`, `talk`), spaces, and an optional expiry.
- **An allowlist, not a filter:** a key opens only the routes and tools marked for agents; a new route is closed to keys until it is marked. Decisions, approvals, trust rules, schedule rules, settings, secrets, effects and the working agreement are never marked. A test lists every route a key can reach.
- **Untrusted by default** (§1.3): what a key adds is a candidate, and what it writes is tainted. What it changes or marks done applies at once, as you can undo it. You can declare a key trusted, when making it or later: what it adds is then yours at once, and what it writes counts as your words.
- **"Working on it":** an agent can note on an item that it is at work, with a link and an end time, after which the note lapses. Jess shows it and doesn't take the same work.
- **`talk`** (D183), off by default: one tool and one route that send a message and return the answer, or the state of the run when it isn't over. Each key has its own chats, which you can read and write in.
  - The run's actor is the key, so nothing in it counts as asked for by you (§1.5): an effect asks unless a rule allows it, and a decline can't be reopened. A key not declared trusted taints the chat, as someone else's words do.
  - Its context and its tools are limited to the key's spaces. Core facts are in it, as in every run, and the key's page says what that means before you turn it on.
  - Cards it causes go to you. The agent only learns that Jess waits for you, then what came of it.
  - Its costs count for the key, which can have a limit a month (§4.7).
- Every write carries an idempotency key, goes through the command layer with the key as its actor, and can be undone.
- **On the tailnet only**, as everything else (§1.9): an agent running in someone's cloud can't reach it.
