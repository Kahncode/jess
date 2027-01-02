# Jess — Technical spec §1: Interface and checks (agreed)

Part of the technical spec; see [00-overview.md](00-overview.md) for the file map and glossary. `§n` = technical spec
section; [features §n] and [user-c §n] are explained in the [spec README](../README.md). §1.1 to §1.13 are in
[01-backbone.md](01-backbone.md).

## 1. Backbone, continued (agreed)

### 1.14 File ownership on the host
Problem seen with Hermes: files written by a container appear owned by the container's internal user ID, so the person
who owns the folder can't read or edit them.

- **One host user, `jess`, owns `/srv/jess/`.** The install script creates it and writes its UID and GID to
  `config/.env`.
- **Everything that writes shared folders runs as that UID:GID:** the `jess` and `secrets` containers, and `brain` for
  its index (`user:` in Compose, from `.env`). Images are built to run under any UID: no user hard-coded in the image,
  `HOME` and caches pointed at writable paths.
- **Humans get access through the group.** Your own login user joins the `jess` group. Shared folders (`data/`,
  `backups/`, `captures/`, `sources/`, `imports/`, `workspaces/`) have the setgid bit, so new files inherit the group,
  and processes run with umask `002`, so files are group-readable and group-writable. The vault master key, `vault/` and
  `state/home-exit/` stay owner-only.
- **Sandbox runs never write host files.** They write only to per-run folders inside the `sandbox` container; `jess`
  copies results back into `workspaces/` as itself. Only `jess`, `secrets` and `brain` mount host folders (`brain`:
  `index/`, and `data/` read-only), beside the proxy's public certificate, which `sandbox` reads, `state/home-exit/`,
  which `home-exit` alone mounts, and for the database, `postgres` and `backups` (§2.8).
- **`db/` stays owned by the Postgres image's user.** Nobody needs to open those files directly; you reach the data
  through Jess or `psql`. `backups/db/` is written by that user too (wal-g), and read by the `jess` group.
- **Checks:** the host updater verifies owner, group and mode of the shared folders at every start and repairs them,
  logging a warning in Activity when it had to. CI has a test that writes a file from each container and asserts it
  comes out owned by `jess` and group-readable (§1.17).

### 1.15 Outside heartbeat
Jess can't tell you it's down if it's down.
- An outside monitoring service (healthchecks.io by default; free tier is enough) holds two checks:
  - **Jess alive:** the worker pings every 5 minutes, **only if** its own checks pass (worker ticking, Postgres
    answering, `secrets` answering).
  - **Backups:** the off-site copy job pings after each successful copy.
- A missed ping makes the service alert you directly (email, or Telegram / Slack if you set it up there), without going
  through Jess.
- The ping addresses are plain settings, not secrets (D82): typed and shown in Settings → Backups. Pings go out through
  `secrets`, which keeps the addresses in a file of its own beside the vault, with when each ping last arrived, backed
  up with it. `jess` asks for a ping and never says where it goes. Addresses are HTTPS only, no redirect is followed,
  and they are saved once a test ping reached each. Pings aren't in Activity. Setup is part of onboarding's backups step
  (optional, recommended).

### 1.16 API and front end
- **REST plus Server-Sent Events, no WebSockets.**
  - All writes are plain POSTs/PATCHes, each with an idempotency key, except the one that relays a secret's value (D66)
    and the one that reads aloud, which changes nothing (D176).
  - **Chat turns stream over SSE.** Each turn is a run on the server; the stream replays its event log (`run_events`),
    so reconnecting (with `Last-Event-ID`) loses nothing. Closing the tab doesn't stop a turn; reopening the chat shows
    where it got to.
  - **One events stream per open app** carries live updates: new decision cards, item and plan changes, run status,
    notifications shown in the app.
- **Typed client:** the FastAPI OpenAPI schema generates the TypeScript client; TanStack Query handles caching and
  refetching.
- **Decision cards are typed JSON:** one schema per template (choose, approve, confirm, fill in), rendered by fixed
  React components. Slack renders the same schemas as Block Kit messages.
- **One-tap answers [features §9b]:** each answer is its own POST with an idempotency key; Undo is a change-set undo
  (§2.7). Offline, answers queue in IndexedDB and go when back online; an approval that has changed or expired meanwhile
  is refused and asked again. An approved effect is stored with a `not_before` 10 seconds ahead; Undo cancels it before
  the doer claims it, and closing the app changes nothing. Answers that need Jess are gathered for a few seconds into
  one turn, on the server.
- **Formats:** the API sends ISO dates and plain numbers; one front-end formatter writes them with `Intl` and the
  browser's locale (`navigator.language`), or `en-<region>` when the override is set. The app sends its locale to the
  server, as it does its time zone. Dates inside text a model wrote are marked in the text and go through the same
  formatter (§4.2) and so do notifications, which the server formats.
- **Markdown** (D211): one parser gives one tree, from which come the elements shown, the words alone for a line of a
  list, and the words read aloud (§6.5). The elements are a fixed set built in React: HTML in a text is its characters,
  an image is a link to its address and never loads, and a link opens only an `http`, `https` or `mailto` address, or a
  page of the Brain. Text from outside sources is never parsed as Markdown.
- **Shortcuts:** stored per user as action → key, unique across all actions. Letters match `event.key`; digits match the
  physical digit row (`event.code`), so they need no Shift on AZERTY; layouts with no Latin letters fall back to the
  key's position.
- **Offline (service worker):** the app shell and the last-seen Today and Inbox are cached read-only. Captures (text and
  voice) and decision answers are queued and sent when back online. Nothing else works offline.
- **Captures** are written to IndexedDB before anything else, each with its own id, which is also its idempotency key,
  so a resend adds nothing twice. They are sent when the app opens, when the network returns, and by Background Sync
  where the browser has it. The server stores a line as a candidate item at once; sorting is a job. What was said with
  it and no longer exists, such as a project removed since, is left out: a capture is never refused for it. A file's
  type is read from its content, and it has a size limit.
- **Android** (D113): the manifest declares a share target (text, address, pictures) handled by the service worker,
  which queues what it receives as a capture marked as outside material, and two shortcuts, Add and Record. A share does
  nothing else: it can't answer, approve or start a chat.
- **Voice:** recorded in the browser and uploaded as a file; transcription happens on the server (§6.3). No live audio
  stream. The recording is saved to IndexedDB in pieces while you speak, so a closed app loses at most the last seconds,
  and the screen is kept on. It is deleted from the device once the server has it, and from the server once its text is
  stored. When transcription fails, the server keeps it and tries again.

### 1.17 CI and testing
Runs in fact. Strawman, to be adapted to what fact already provides.
- **Every PR:**
  - ruff, a type checker (pyright or mypy), pytest.
  - **Solver property tests** with Hypothesis: no collisions, never in the past, hard rules respected, priority beats
    stability; plus regression weeks from Hermes, summer-time, trip and time-off cases (§3.6).
  - **Migrations** applied and rolled back on a real Postgres service container; from 1.0, expand/contract checked (the
    previous release's tests run against the new schema).
  - **Security tests:** each kind of run gets exactly the grants and network policy of the trifecta table (§1.3); the
    broker refuses sends without a grant; egress policies hold; placeholders are swapped only for allowed hosts and fail
    closed otherwise; the confidentiality check flags a cross-client draft; a fake MCP server that changes a tool
    description gets that tool withheld (§5.2); sub-runs can't use denied tools (§1.4); the sandbox validate step
    refuses weaker settings (§1.6).
  - **Invariant tests**, one per rule no run may break, whatever its prompt or grants: a run can't create or settle an
    approval grant; can't raise its own budget or resume a run stopped by the budget; can't change its own routine's
    model, schedule or grants; can't write the working agreement or trust rules; can't write after its fence token is
    invalidated; can't re-propose a declined action to the same target without a new message from you.
  - **Prompt cache test:** the stable part of each job kind's context is byte-identical across turns (§4.5).
  - **File ownership test** (§1.14).
  - Front end: TypeScript check, Vitest.
  - Image build.
- **Nightly:**
  - **End-to-end:** the whole Compose stack against a fake Google (recorded responses) and a fake MCP server, with
    Playwright driving the PWA through capture → plan → decision → draft.
- **By hand:** the **model benchmark**, for Jess's developers (D122): a workflow, and the same script locally, that runs
  saved cases against the models given to it and writes a table of results and cost. Never at night, never required to
  merge, never on a user's server.
- **Release:** a versioned image to GHCR; the updater picks it up (§1.10).

### 1.18 Security self-check
- **`jess doctor --security`**, run by the host updater at every start and after every update, and in CI against the
  Compose file. It checks, among others:
  - each run kind's egress policy, and that no token or key sits in the environment of `jess`, `sandbox` or `brain`;
  - no Google token, client secret or key, nor a model's key, outside `secrets`: in an environment, in `config/`, in a
    file mounted in a container or in a recent log;
  - the broker's rules for calendars, guests and mail, tried in the `secrets` container (§5.1);
  - that the process that reads files can reach nothing (§2.9);
  - no setting that can send Google sign-ins elsewhere than to Google, or the OpenRouter key elsewhere than to
    OpenRouter, which only the end-to-end tests have (§1.17);
  - the sandbox hardening and per-run isolation settings (§1.6);
  - permissions of the vault, the master key file and the shared folders (§1.14, §6.1);
  - the send probe: a drafts-only Gmail token can't send (§1.5);
  - that the tailnet is the only listener (§1.9): Jess listening publicly is a failure, another program or SSH doing so
    is a warning;
  - when the home route is on: `home-exit` reachable only from the home route's proxy, Jess's own tailnet address not
    reachable through it, and its public IP different from the VPS's (§5.5). An address reached is a failure that names
    the step of the guide to follow again: Tailscale's rule is what holds here (D191).
- Failures go to Activity and notify as "a failure of something you depend on" [features §22]. A check that timed out is
  made once more, later in the same run. One that still can't be made counts as a failure for an update, but its card
  says that it couldn't be made, not that the server may be less protected.
- **No insecure defaults** [features §2]: every security setting ships in its safe position; a setting that weakens
  protection must be turned on explicitly, and the self-check reports it while it's on.

### 1.19 Themes
How a user's theme works [features §23]. What a theme can rely on is in [DESIGN.md](../../design/DESIGN.md), Themes.

- **Files:** `data/theme/draft/` and `data/theme/live/`, each with a `theme.css` and any other CSS, fonts and images
  beside it. Uploads and Jess write to `draft/`; Keep copies it over `live/`. Both are in the data repo (§1.13), so git
  keeps the history. A `theme_enabled` setting turns the theme on or off (off by default).
- **Loading:** the API serves the files as they are, to a signed-in session. The app adds one `<link>` to `theme.css`
  after its own styles; `@import` and relative URLs work as in any CSS. The service worker caches the live theme with
  the app shell.
- **The theme wins without tricks:** all of Jess's CSS, tokens and Tailwind's utilities included, is in cascade layers
  and the theme is in none, so any theme rule overrides Jess's, whatever its specificity. The exception is Jess's
  reduced-motion rule: it is `!important`, which a layer makes stronger, so the device's setting wins for CSS animations
  and transitions. The pencil's code checks the same setting itself.
- **Preview** loads `draft/` in the current tab only. A timer goes back to the previous state after 15 seconds unless
  Keep is pressed.
- **`?theme=off`** skips the `<link>` in that tab until it is closed.
- No validation, sanitizing or contrast check of the CSS (D50).
- **`theme.json`** (D61), optional, beside `theme.css`: a typed model with `name` (plain text, 1 to 24 characters, no
  `<`, `>` or line break), `logo` (an SVG, PNG or WebP file of the folder) and `icon` (a square PNG of at least 512 px
  of the folder), each a plain file name. It is the only JSON file a theme holds. An upload of it with an unknown key, a
  field that doesn't hold, a missing file or a path is refused with a reason; so is replacing a file it names with one
  that no longer fits, removing one, and a Keep whose `theme.json` doesn't hold. Read back, a field that no longer holds
  is Jess's own, so a theme edited by hand never breaks the app. A theme may hold SVG files: they are only ever images
  (an `<img>` or a CSS `url()`, where no script runs), and opened as a document they are sandboxed like any theme file.
- **One source for the name:** `jess.assistant.assistant_name` gives the live theme's name while the theme is on, else
  "Jess". Everything the backend says as the assistant takes the name from it: the manifest now, Web Push titles (§3.12)
  and the prompts that name the agent (§4.2) when they are built. The web app gets the same name, logo and icon with the
  theme (`GET /api/theme`), uses them only once the frame has started the theme, and its copy names the assistant only
  through them; a test fails on a hard-coded "Jess" in the app's copy outside the screens before sign-in.
- **Logo, title, manifest:** a custom logo is a plain `<img>` in place of Jess's, the same size, never inlined. The
  page's title is the name; its icon links are the theme's icon. The API serves the web app's manifest
  (`/api/manifest.webmanifest`) from the built app's, with the live theme's name and icon to a signed-in session and
  Jess's own to anyone else; the page fetches it with credentials, and the service worker caches it with the live theme.
  A preview changes the name and logo of its tab alone, never the installed app's icon.

### 1.20 Keys for your other agents
Other agents reach Jess's items through the API or an MCP server that `jess` serves over streamable HTTP, on the same
commands (D130) [features §18b].
- **One key per agent**, made in Settings, shown once and stored as a hash. It has rights (`read`, `add`, `update`,
  `talk`), spaces, and an optional expiry.
- **An allowlist, not a filter:** a key opens only the routes and tools marked for agents; a new route is closed to keys
  until it is marked. Decisions, approvals, trust rules, schedule rules, settings, secrets, effects and the working
  agreement are never marked. A test lists every route a key can reach.
- **Untrusted by default** (§1.3): what a key adds is a candidate, and what it writes is tainted. What it changes or
  marks done applies at once, as you can undo it. You can declare a key trusted, when making it or later: what it adds
  is then yours at once, and what it writes counts as your words.
- **"Working on it":** an agent can note on an item that it is at work, with a link and an end time, after which the
  note lapses. Jess shows it and doesn't take the same work.
- **`talk`** (D183), off by default: one tool and one route that send a message and return the answer, or the state of
  the run when it isn't over. Each key has its own chats, which you can read and write in.
  - The run's actor is the key, so nothing in it counts as asked for by you (§1.5): an effect asks unless a rule allows
    it, and a decline can't be reopened. A key not declared trusted taints the chat, as someone else's words do.
  - Its context and its tools are limited to the key's spaces. Core facts are in it, as in every run, and the key's page
    says what that means before you turn it on.
  - Cards it causes go to you. The agent only learns that Jess waits for you, then what came of it.
  - Its costs count for the key, which can have a limit a month (§4.7).
- Every write carries an idempotency key, goes through the command layer with the key as its actor, and can be undone.
- **On the tailnet only**, as everything else (§1.9): an agent running in someone's cloud can't reach it.
