# AGENTS.md: Jess

Project instructions for coding agents (Claude Code, Codex, OpenCode, pi). Claude Code loads this file through the
one-line `CLAUDE.md` shim; personal preferences go in `CLAUDE.local.md` (gitignored).

---

## Project Overview

**Project:** Jess, a security-first, tasks-first personal assistant that asks little. Code owns state, rules and time; a
model is called only for judgment.

**Shape:** self-hosted, one instance per user, on a VPS reachable only over the user's tailnet. A FastAPI API and
worker, a React PWA, and separate containers for credentials, sandboxed tools and the brain.

**Documentation:** [See docs/README.md](docs/README.md): the spec, the plan, the decisions and the research.

Before specifying, planning or building anything, read [docs/spec/README.md](docs/spec/README.md). It maps topics to
files and sections: load only what the task needs.

---

## Project Structure

```
jess/
├── AGENTS.md              instructions for agents (CLAUDE.md is the @AGENTS.md shim)
├── README.md              for people: what Jess is
├── pyproject.toml         the app's package, its tools' settings, and the uv workspace
├── compose.dev.yaml       PostgreSQL 18 for development
├── tare.yaml              how the tare dashboard groups the code into modules
├── deploy/                the production Compose file, PostgreSQL's first-start files, the settings of the sandbox's proxies and what starts Tailscale for the home route, what goes in /srv/jess/config
├── .claude/settings.json  shared Claude Code permissions
├── .github/               CI (`ci-ok` is the one required check), the Nightly workflow (the end-to-end journeys), the Model benchmark workflow (by hand), the tare workflow (the code's daily measures, on GitHub Pages), the Release workflow, secret scan rules, Dependabot
├── jess/                  the app: API, worker, jobs, imports, the agents' tools, the script library's checks and seed (`library/`), the skills' limits and those that come with Jess (`skills/`), database, migrations, config, Dockerfile
├── jess_brain/            the `brain` container: what runs GBrain, the brain's search, with its own image; the standard library alone, never imports `jess`
├── jess_backups/          the `backups` container: the database's nightly full backup with wal-g, in the image; never imports `jess`
├── jess_sandbox/          the `sandbox` container: runs programs for Jess, each apart from the others with bubblewrap, with its own image; the standard library and `shared/sandbox_frames.py` alone, never imports `jess`
├── jess_secrets/          the `secrets` container: the encrypted vault, the broker, the sign-ins to Google accounts and to MCP servers, the backups' copy to an S3 bucket, the outside heartbeat's pings, what the home route's Tailscale is told, the lookups of domains, what each run may reach from the sandbox and their service, in the image; never imports `jess`
├── shared/                settings and logging, under the app; never imports `jess`
├── host/                  the host tools (`jess` command), an independent package; never imports `jess`; tests in host/tests
├── tests/                 the app's tests, with the fake Google (`fake_google/`), the fake OpenRouter, the fake OpenAI and Anthropic (`fake_makers.py`), the fake push service (`fake_push.py`), the fake MCP servers (`fake_mcp.py`, on the web; `local_servers.py`, in the sandbox) and the end-to-end stack's Compose override (`e2e/`)
├── dev/postgres/          the database accounts and database, for development and tests
├── scripts/               Python development scripts and their tests; `benchmark/` is the model benchmark's parts and cases
├── brand/pencil/          the generated pencil images, sources of their masks (scripts/pencil_masks.py); never shipped
├── web/                   the web app (React PWA), served by the API in the image
│   ├── src/components/    the component library; its look is src/styles/components.css, its pencil src/pencil/
│   ├── src/guides/        the setup guides: what to set up outside Jess, as typed data
│   ├── e2e/               the end-to-end journeys (Playwright)
│   ├── src/gallery/       the component gallery at /gallery, in development builds only
│   └── design/            design tokens, the mockups page and its sources, fonts, pencil masks and app icons
└── docs/
    ├── README.md          index of all documentation
    ├── spec/              the target design
    │   ├── README.md      how to read the spec, topic map
    │   ├── features/      what Jess does, one file per group of sections
    │   ├── decisions.md   why, and what was rejected: the rules, what is open, and the files of entries
    │   ├── decisions/     the entries by number (D1, D2…), 50 a file
    │   ├── technical/     how it is built, one file per section (§1 in two: 01 and 08)
    │   └── backlog/       topics not specced yet
    ├── guides/            how the code is written: backend conventions
    ├── as-built/          what is built so far, separate from the spec
    ├── brand/             voice guide and brandbook
    ├── design/            design system rules
    ├── plan/              milestone order and scope: 00 is the way in, then gate D and M0 to M21 in three files
    └── research/          evidence: competitors and user setups
```

Whoever adds a top-level folder adds it here in the same change.

What to read first:

- Before writing backend code: [docs/guides/backend.md](docs/guides/backend.md): layout, settings, the data repository,
  health and logging.
- Before changing a table, or writing a query or a migration: [docs/guides/database.md](docs/guides/database.md):
  accounts, sessions and transactions, row-level security and migrations.
- Before writing user data, or asking the user with a card: [docs/guides/commands.md](docs/guides/commands.md).
- Before writing a route: [docs/guides/api.md](docs/guides/api.md).
- Before writing a job, a routine or a condition: [docs/guides/jobs-and-wakes.md](docs/guides/jobs-and-wakes.md).
- Before using a secret or reaching a user's account:
  [docs/guides/secrets-and-providers.md](docs/guides/secrets-and-providers.md).
- Before writing an agent's run or a tool: [docs/guides/agent-runs.md](docs/guides/agent-runs.md).
- Before changing the script library or what a new instance starts with:
  [docs/guides/scripts.md](docs/guides/scripts.md).
- Before writing or reviewing a test: [docs/guides/testing.md](docs/guides/testing.md).
- Before writing front-end code: [docs/guides/frontend.md](docs/guides/frontend.md): structure, addresses, the API,
  formats, the service worker and tests.
- Before adding a screen, a settings page, an onboarding step, a setup guide or a card:
  [docs/guides/frontend-screens.md](docs/guides/frontend-screens.md).
- Before writing styles or a component, or showing Markdown:
  [docs/guides/frontend-styles.md](docs/guides/frontend-styles.md):
  layers, tokens, modes, Markdown and the theme.
- Before writing an end-to-end journey: [docs/guides/end-to-end.md](docs/guides/end-to-end.md).
- Before changing the Release workflow or the image's signature: [docs/guides/releasing.md](docs/guides/releasing.md).
- Before changing the installer: [docs/guides/installing.md](docs/guides/installing.md).

---

## Tech Stack Details

Settled in `docs/spec/technical/01-backbone.md` §1.11. Don't substitute or add to it without a decision.

| Area       | Choice                                                      | Why                                                    |
| ---------- | ----------------------------------------------------------- | ------------------------------------------------------ |
| Backend    | Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic         | Built from the owner's `py-fastapi-template`           |
| Database   | PostgreSQL                                                  | One instance per user; no Supabase (D13)               |
| Jobs       | procrastinate (queue in Postgres)                           | Jobs are short: wake, think, act once, sleep (D6)      |
| AI         | Pydantic AI under Jess's own harness; models from OpenRouter, OpenAI or Anthropic | Typed outputs that code applies; no LangChain (D7); no place is required (D212) |
| Scheduling | OR-Tools CP-SAT                                             | A solver places time slots, never a model              |
| Recordings | PyAV (FFmpeg's libraries)                                   | Decoded and cut on the server for any speech model (D114) |
| Files      | pypdf, PDFium (pypdfium2), openpyxl; the standard library for the rest | Read in a process that can reach nothing (D152) |
| Front end  | React and Vite PWA, Tailwind, TanStack Router and Query, Web Push; `mdast-util-from-markdown` with its GitHub extensions | One home on desktop and phone, no app stores (D12, D51); one parser for every Markdown text (D211) |
| Live data  | REST and Server-Sent Events                                 | Streams replay from an event log (§1.16)               |
| Deployment | Docker Compose on a VPS, Tailscale, images on GHCR          | Self-hosted, with a host updater that can roll back    |

**Not used:** Temporal, Redis, Kubernetes, Supabase, LangChain, WebSockets, a separate vault product, Make.

---

## Development Commands

Every command runs from the repository root. The API, the worker and the migrations read their settings from the file
`CONFIG_YAML_PATH` names: set it once per shell, `export CONFIG_YAML_PATH=jess/config/config.local.yaml` (PowerShell:
`$env:CONFIG_YAML_PATH = "jess/config/config.local.yaml"`).

**Install** (uv, git with git-lfs, and Node.js 22 or 24 with pnpm: `corepack enable pnpm` installs the version
`web/package.json` pins)

- `uv run --no-project python scripts/setup.py`: install the dependencies (`uv sync --locked`,
  `pnpm --dir web install --frozen-lockfile`) and the git hooks.

**Database** (PostgreSQL 18, with the accounts of `dev/postgres/`)

- `docker compose -f compose.dev.yaml up -d --wait`: start PostgreSQL in Docker; the first start creates the accounts
  and the `jess` database. Without Docker, run the two files of `dev/postgres/` with `psql` as a superuser on your own
  PostgreSQL.
- `uv run python -m jess migrate upgrade head`: apply the migrations; `migrate downgrade base` rolls them all back, and
  any Alembic command works after `migrate`.
- `uv run python -m jess migrate revision --rev-id 0002 -m "add items"`: write a new migration,
  `jess/migrations/versions/0002_add_items.py`, and its name in `jess/migrations/latest.txt`, which makes two branches
  that each add one conflict.

**Run**

- `uv run python -m jess api --reload`: the API on <http://localhost:8080> (docs at `/docs`), restarting when the code
  changes.
- `uv run python -m jess worker`: the job worker.
- `uv run python -m jess secrets [create-key | recovery-kit | rotate-key | new-vault]`: the `secrets` container's
  service, its one-shot step that makes the vault's master key on the first start, the recovery kit, or a new master key
  or a new vault in the place of one that can't be opened (both with the service stopped). Its settings are its own:
  `CONFIG_YAML_PATH=jess_secrets/config/config.local.yaml`, in the folder `scripts/stack.py prepare` sets up.
- `uv run python -m jess secrets [create-egress-keys | egress-rules | push-rules | fetch | write-rules | mail-rules |
  drive-rules]` and `uv run python -m jess data [save | go-back TIME | return-to COMMIT |
  restore BUNDLE [OBJECTS] | objects BUNDLE]`: what the stack's start and the host
  tools run in Jess's containers, for the keys of the sandbox's way out, going back to a time, a restore and the
  self-check; you never need them by hand.
- `uv run python -m jess backups [now]`: the `backups` container's nightly full backup of the database, or one now:
  `sudo docker compose … exec backups python -m jess backups now` on a server. It needs wal-g and PostgreSQL's files, so
  it runs in the production stack only.
- `uv run python -m jess brain-search "words"`: search the brain's pages as Jess does, as JSON: how it searched
  (`meaning`, `words` or `files`), and the pages.
- `uv run python -m jess confined [PATH…]`: whether the process that reads files can reach the network, a program or
  each file given, tried from inside it. Exits 1 if anything got through. Linux only.
- `uv run python -m jess sandbox-probe`: what a program run in the `sandbox` container could reach, tried from inside
  runs, as JSON: each rule, and whether it holds. Exits 1 if one doesn't. It needs the production stack:
  `docker compose … exec api python -m jess sandbox-probe`; `jess doctor --security` runs it.
- `uv run python -m jess home-probe`: whether the home route still keeps out of your tailnet, as JSON: each rule, and
  whether it holds; `{}` when it isn't turned on or its computer is off. Exits 1 if one doesn't.
  `jess doctor --security` runs it in the `api` container.
- `uv run jess`: the host tools' command.
- `uv run jess doctor --security [--json] [--root .tmp/jess]`: the security self-check of a running stack (root folder
  `$JESS_ROOT`, default `/srv/jess`). Exits 1 on a failure, never on a warning; `--json` is for the updater.
- `uv run python -m jess setup-code`: a setup code, to create a passkey in development at <http://localhost:5173> (Use a
  code). On a server, `sudo jess setup-code` runs it in the `api` container.
- `uv run python -m jess send-probe`: whether each mailbox's sign-in could send mail, without sending;
  `jess doctor --security` runs it in the `api` container.
- `sudo uvx --from 'git+https://github.com/Kahncode/jess@vX.Y.Z#subdirectory=host' jess install [--dry-run]`: on a
  server, review it and install that release ([docs/guides/installing.md](docs/guides/installing.md)). Linux only, as
  root; never run it on your own machine.
- `sudo jess layout`: on a server, create the folders and secrets this release needs, and load the sandbox's AppArmor
  profile. `jess update` runs it from the new release's host tools; you rarely need it by hand.
- `sudo jess update [--rollback | --check]` and `sudo jess status`: on a server, install the newest release now (held
  until healthy, rolled back with the snapshot otherwise), or with `--check` only offer it, and show the release, the
  last update and the pause ([docs/as-built/updater.md](docs/as-built/updater.md)). A systemd timer runs
  `jess update --scheduled` nightly, which follows the update mode set in Jess. Linux only, as root.
- `sudo jess go-back`: on a server, carry out the going back to a time, or its undoing, that a passkey confirmed in
  Settings, Backups. A systemd path unit runs it; by hand, it finishes one that was interrupted
  ([docs/as-built/updater.md](docs/as-built/updater.md#going-back-to-a-time)). Linux only, as root.
- `sudo jess home-route`: on a server, start or remove the two containers of browsing from home, as asked in Settings
  ([docs/as-built/home-route.md](docs/as-built/home-route.md)). A systemd path unit runs it; you never need it by hand.
  Linux only, as root.
- `sudo uvx --from 'git+https://github.com/Kahncode/jess@vX.Y.Z#subdirectory=host' jess restore [--kit FILE]`: on a new
  server, bring Jess back from the bucket with the recovery kit
  ([docs/guides/installing.md](docs/guides/installing.md#restore-on-a-new-server)). Linux only, as root; never run it on
  your own machine.
- `sudo jess restore --test`: on a server, restore the bucket's last backup beside Jess, check it, delete it and tell
  Jess ([docs/as-built/updater.md](docs/as-built/updater.md#the-restore-test)). A systemd timer runs it monthly. Linux
  only, as root.
- `sudo jess recovery-kit` and `sudo jess rotate-key`: on a server, print the recovery kit, which holds the vault's
  master key, or give the vault a new key and print the new kit
  ([docs/guides/installing.md](docs/guides/installing.md#the-recovery-kit)). As root.
- `sudo jess new-vault`: on a server, when the vault can't be opened, start again with an empty one; the old one is kept
  beside it ([docs/guides/installing.md](docs/guides/installing.md#without-the-vault)). As root.
- `pnpm --dir web dev`: the web app on <http://localhost:5173>, reloading on change, with the API's addresses forwarded
  to the API on port 8080. The component gallery is at <http://localhost:5173/gallery>.
- `pnpm --dir web build`: type check and build the web app into `web/dist/`, as the image does.
- `uv run scripts/api_client.py`: generate the web app's API types (`web/src/api/schema.ts`) from the API's routes and
  models, after changing either; `--check` verifies them.

**Production stack** (Linux or macOS, Docker; `deploy/compose.yaml`)

- `uv run scripts/stack.py up [--address URL]`: prepare `.tmp/jess` as the installer prepares `/srv/jess` (shared
  folders, `backups/` and its folders, `imports/`, `index/`, `vault/` and the master key's folder `config/vault-key/`,
  passwords in `config/secrets/`, `config/.env` with your UID and GID and Jess's address, `http://localhost:8080` by
  default), build the three images (`jess:local`, `jess-brain:local` from `jess_brain/Dockerfile` and
  `jess-sandbox:local` from `jess_sandbox/Dockerfile`), load the sandbox's AppArmor profile with sudo where the machine
  has AppArmor, and start PostgreSQL, the migrations, the API (<http://127.0.0.1:8080>), the worker, `secrets`,
  `backups`, `brain` and `sandbox`, waiting until they are healthy. `down` stops it; `prepare` only prepares the folder.
- On a server, the same stack:
  `docker compose --env-file /srv/jess/config/.env -f deploy/compose.yaml up --detach --wait`.

**Check** (CI runs all of them, behind the single required check `ci-ok`)

- `uv run ruff check .` (fixes what it can) and `uv run ruff format .`: lint and format.
- `uv run lint-imports`: `shared`, `jess_backups`, `jess_brain`, `jess_sandbox`, `jess_secrets` and `host` never import
  `jess`; only `jess/providers/registry.py` imports a provider's adapter; only `jess/ai/client.py`, `jess/ai/speech.py`,
  the captures' transcription (`jess/commands/captures/transcribing.py`) and the chat's turn (`jess/chat/turn.py`)
  import `jess/ai/typed.py`; only the notifications' own code and a routine's end (`jess/commands/runs/alerts.py`)
  import what notifies; `jess/solver` and `jess/parsing` import nothing else of Jess.
- `uv run pyright --threads 4`: type check, in threads that each have a heap of their own: in one process it can run out
  of memory.
- `uv run pytest <test files>`: the app's and the host tools' tests. They start a throwaway PostgreSQL from the
  installed binaries (`pg_ctl`); with Docker instead, set
  `JESS_TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/postgres` to use the Compose one, and add
  `-n 0`. Those of the sandbox's proxy need its program, or are skipped
  ([docs/as-built/egress.md](docs/as-built/egress.md#tests)). Name the files to run: CI alone runs the full suite. They
  run in a process per core, at most four, each with its own server; `-n 0` runs them in one, for a debugger or a server
  of your own.
- `uv run scripts/change_tests.py [<pytest arguments>]`: the test files the branch adds or edits, compared to
  `origin/main`, and a few that check the whole app: fact's `test` check. Run the tests of what you change yourself; CI
  alone runs the full suite.
- `uv lock --project jess/library/seed`: lock the script library a new instance starts with again, after changing its
  `pyproject.toml`; the sandbox's image takes its tools from it.
- `uv run actionlint`: the workflows.
- `uv run scripts/file_lengths.py`: no code file over 300 lines; a generated file is left out by adding it to the
  script's `GENERATED`.
- `pnpm --dir web lint` (`pnpm --dir web format` fixes the formatting), `pnpm --dir web typecheck` and
  `pnpm --dir web test`: the web app's ESLint and Prettier, TypeScript and Vitest.
- `uv run scripts/design_system.py`: rebuild the design tokens' CSS and the mockups page (from
  `web/src/styles/components.css` and `web/design/src/`); `--check` verifies them and the contrast.
- `uv run scripts/pencil_masks.py`: make the pencil images' masks from `brand/pencil/`; `--check` verifies them.
- `uv run scripts/app_icons.py`: rebuild the app icons from the logo; `--check` verifies them.
- `uv run --with pytest --with pillow --with numpy pytest scripts/tests`: test the scripts.

**End to end** (Linux or macOS, Docker; CI runs it each night, not in `ci-ok`)

- `uv run scripts/e2e.py [--no-build] [--keep] [-- <Playwright arguments>]`: build the three images, start a new
  production stack of its own against a fake Google, OpenRouter and push service, run every journey of `web/e2e/` in a
  browser on a computer and a phone, and remove it. `-- --project phone task` runs only those of `task.spec.ts`, on the
  phone. A failure leaves its trace and screenshot in `web/test-results/`. How to add a journey:
  [docs/guides/end-to-end.md](docs/guides/end-to-end.md).

**Model benchmark** (by hand only; it spends money)

- `uv run scripts/model_benchmark.py --models "vendor/one vendor/two" [--job JOB] [--limit DOLLARS]`: how well models do
  Jess's own jobs, and what it costs, as a Markdown table. Needs `OPENROUTER_API_KEY`; never run it without being asked.
  How to run it and add a case: [docs/guides/model-benchmark.md](docs/guides/model-benchmark.md).

**Release** (the owner only, from GitHub: [docs/guides/releasing.md](docs/guides/releasing.md))

- `uv run --no-project scripts/release.py`: preview the next version and its release notes, as the Release workflow
  computes them.

**Tooling already chosen:** `uv`, `ruff`, `pyright`, import-linter, `pytest` with Hypothesis for the solver, Vitest for
the front end. Scripts are Python, no bash. Development works on Windows, macOS and Linux; the host tools and Jess
itself run on Linux only.

---

## Key Patterns & Conventions

These shape almost every change. The cited sections of `docs/spec/technical/` hold the details.

- **Lowest rung that works:** a script, then a script with one narrow typed model decision, then an agent run only for
  exploration.
- **One primitive:** everything is an item with optional facets. Behaviour follows facets, never the preset name (§2.2).
- **Command layer:** every write goes through it, giving change sets, undo and Activity (§2.1).
- **Typed facets:** anything code acts on is a typed column with constraints. JSONB is only for data code never decides
  on (§2.1).
- **Ids and times:** UUIDv7; `timestamptz` in UTC; date-only values are dates in the user's time zone. Every row has
  `user_id` (§2.1).
- **Typed model output:** validated, one retry, then a typed failure. Code never parses free text from a model (§4.2).
- **API:** every write carries an idempotency key, except those whose body may hold a secret's value (a secure field,
  D66, and a pasted MCP configuration) and the one that reads aloud (D176); the TypeScript client is generated from the
  OpenAPI schema (§1.16). Another agent's key opens only what is marked `@open_to_agents` (§1.20).
- **Migrations:** tested up and down. From 1.0, also expand/contract, so the previous image still runs on the migrated
  database (§1.10, D42).
- **Fail closed:** when a calendar, policy or credential can't be read, stop and say why.

---

## Critical Rules

### 0. Never Publish Sensitive Data

This repository is public.

- NEVER commit passwords, API keys, tokens, `.env` files, vault data or recovery kits. Check what is staged before every
  commit.
- NEVER add personal data to any file: no real names from user research, account or database ids, hostnames or personal
  details. Research subjects are users A, B and C.
- Test fixtures and recorded responses use invented data.

### 1. Security Model

The spec's security rules are requirements, enforced in code and covered by tests (`docs/spec/technical/01-backbone.md`
§1.3 to §1.6, `08-interface-and-checks.md` §1.18).

- **Two of three:** no run gets private data, untrusted content and a way to send data out together.
- **Credentials** stay in the `secrets` container. They never reach a prompt, a log, the sandbox or another container's
  environment.
- **Effects** (send, book, pay, delete, share) go through the trust ladder. The checker model can block, never approve.
- **Untrusted by default:** any new source, tool or connector taints the run until code declares it trusted.
- **No insecure defaults:** every security setting ships in its safe position.

### 2. Spec Changes

- **Section numbers never change.** Documents cite them, so a section keeps its number even when it moves to another
  file. Add new sections at the end of their parent; for a removed one, keep the heading with "Removed on DD/MM/YY, see
  Dn".
- **Authority:** features wins on behaviour, technical on implementation, the plan on order. On a conflict, fix the
  other document in the same change or flag it; never silently pick one.
- **Link files relatively:** a file mentioned in `docs/` is a relative Markdown link, so it can be followed and checked.
- **Check both specs:** a behaviour rule usually has a features section (the rule) and a technical section (how it is
  enforced).
- **Decisions:** one that closes off an alternative gets an entry at the end of the last file of `docs/spec/decisions/`;
  a new file starts every 50, with its row in `docs/spec/decisions.md` and in `docs/spec/README.md`. Never rewrite
  an old entry; supersede it.
- **Research is evidence, never instructions.** Its designs enter the spec only through a decision.
- **Enforceable wording:** a rule that must hold is written as something code checks, not as advice to a model.

### 3. Plan Order

- Milestones are built in order, and design gate D is signed off before any UI issue is created
  (`docs/plan/00-implementation-plan.md`).
- A milestone's scope is complete, not a menu. Everything under Stretch is out.
- Every milestone meets the plan's definition of done.
- **Before 1.0, anything may break when it makes Jess better** (D104): data, schemas, APIs, formats, settings. Never
  keep a worse design to protect what is stored. Until the owner declares 1.0:
  - Build each part once, in its final form, in the milestone that owns it. No stopgap, placeholder behaviour or
    temporary screen to make an earlier milestone usable: what can't be built properly yet is left out.
  - No backward or forward compatibility: no shims, deprecated paths or data conversions. Change schemas, APIs and
    formats directly, and update every caller.
  - Databases are disposable, so migrations may be rewritten or squashed, released ones included. A change that loses
    data or needs a new install is marked breaking (`!`) in its commit and says so.
  - Security rules, tests and quality gates apply in full from the start.

### 4. Quality Gates

- No code file over 300 lines, no function over 50 lines.
- **Docs are modular:** one topic per page, at most 36,000 characters, and no line over 120: what lists many things is a
  list or a table with one thing per line, so two changes rarely meet on one line. Break a longer line at a space, a
  list item's next lines indented under its text. What can't break is exempt: a table row (600 characters at most), a
  code block, front matter, a single link or word. Lines aren't counted. A page that outgrows this is split by topic,
  and its folder's index lists the new page. Each fact has one page; others link to it. `docs/research/` and
  `docs/brand/` are left as they are.
- **CI runs the full suite, and is the only place that does.** Before committing, run the test files you changed and
  those that cover the code you touched, by name. fact then runs `scripts/change_tests.py`.
- Before you write, change, delete or review a test, read the general testing rules (`/kahnclaude:testing`, or those in
  a fact run's prompt) and Jess's own ([docs/guides/testing.md](docs/guides/testing.md)): the fewest tests that pin the
  behaviour, at the cheapest level that can fail.
- Anything the security model depends on has a security test; a rule no run may break has an invariant test (§1.17). One
  for each rule, where it is enforced, not one for each feature that goes through it.

### 5. Git Workflow

- **Until M0 starts:** docs and scaffolding may be committed straight to `main`.
- **From M0 on:** branch first (`feat/`, `fix/`, `docs/`, `refactor/`), then a PR into `main`.
- Commit messages and PR titles follow [Conventional Commits](https://www.conventionalcommits.org):
  `type(scope): subject`. One logical change per commit.
- Worktrees go in `.claude/worktrees/<name>`.

### 6. Ask Before Deploying

- NEVER deploy, release an image or touch a live instance without an explicit "yes, deploy this".

### ALWAYS DO

- Read the spec sections a task cites before changing code or docs.
- Read [docs/design/DESIGN.md](docs/design/DESIGN.md) before designing or changing any UI.
- Update this file when commands, structure or conventions change.
- Once code exists, describe what is built in `docs/as-built/`, separate from the spec.

### NEVER DO

- Never commit or push without being asked.
- From 1.0 on, never edit a migration that has been released.
- Never record progress in the spec: it describes the target.

---

## When Something Seems Wrong

- **Spec and code differ?** The spec is the target, so check the plan: the part may belong to a later milestone.
- **Two documents disagree?** Apply the authority order in Critical Rules, section 2.
- **A choice looks odd?** Search `docs/spec/decisions/` before proposing to change it.
- **A citation is unclear?** `docs/spec/README.md` explains [features §n], [tech §n] and [user-c §n], and maps sections
  to files.
