# Backend conventions

How the Python side of Jess is laid out and written: the API, the worker and the host tools. The target design is in the
[technical spec](../spec/technical/01-backbone.md) (§1.8, §1.11,
[§1.14, §1.17](../spec/technical/08-interface-and-checks.md)) and its [data principles](../spec/technical/02-data.md)
(§2.1); this guide is how the code follows it.

## Package layout

| Folder | What it is | May import |
| --- | --- | --- |
| `jess/` | The app, [part by part](#the-parts-of-jess) | `shared` |
| `shared/` | The library under the app, [part by part](#the-parts-of-shared) | nothing of Jess |
| `host/` | The host tools, an independent package (`jess-host`, module `jess_host`) with the `jess` command. Linux only. | nothing of Jess |
| `jess_backups/` | The `backups` container (tech §2.8): the database's nightly full backup with wal-g, in Jess's image. Why it is a container of its own is in its `__init__.py`. | `shared` |
| `jess_secrets/` | The `secrets` container (tech §1.2, §6.1): the vault, secure fields, the broker, the sign-ins to Google accounts and to MCP servers, the backups' copy to your bucket, the heartbeat's pings and their service, in Jess's image. Why it is a container of its own is in its `__init__.py`. | `shared` |

import-linter enforces the last column (`[tool.importlinter]` in `pyproject.toml`); CI runs it.

- Each container of Jess's own code but `jess` gets its own top-level folder, and its own contract that it never imports
  `jess`.
- `jess_brain/`, the [`brain` container](../as-built/stack.md#compose-stack), has its own image too, of the standard
  library alone, so it doesn't import `shared` either.
- `jess_sandbox/`, the [`sandbox` container](../as-built/sandbox.md), is the same, but for the frames of its connection
  with Jess (`shared/sandbox_frames.py`).
- The contracts of `jess/solver` and `jess/parsing` list what each may not import by name, so whoever adds a module
  directly under `jess/` adds it to both.

The API and the worker are two processes of one image (`jess/Dockerfile`), started by `python -m jess`:

| Command | Runs |
| --- | --- |
| `python -m jess api [--reload]` | the API, served by uvicorn |
| `python -m jess worker` | the job worker, and its tick |
| `python -m jess migrate <alembic command>` | the migrations, as the owner account |
| `python -m jess healthcheck api\|worker` | the container's health check: exit 0 when healthy |
| `python -m jess setup-code` | a new setup code, printed on its own line: `jess setup-code` runs it in the `api` container |
| `python -m jess secrets […]` | the `secrets` container: its service, or [one of its commands](#the-commands-of-secrets) |
| `python -m jess data [save\|go-back\|return-to\|restore\|objects]` | the data repository while Jess is stopped, for `jess go-back`, `jess restore` and its test |
| `python -m jess backups [now\|install-wal-g]` | the `backups` container: its nightly full backup, one now, or the one-shot step that gives PostgreSQL wal-g ([as built](../as-built/backups.md#local-backups)) |
| `python -m jess home-probe` | whether the [home route](../as-built/home-route.md#the-self-check) still keeps out of your tailnet, as JSON: exits 1 if not; `jess doctor --security` reads it |
| `python -m jess send-probe` | whether each mailbox's sign-in could send mail, as JSON; nothing is sent: `jess doctor --security` reads it |
| `python -m jess confined [PATH…]` | what the process that reads files can reach, tried from inside it, as JSON: exits 1 if anything got through ([as built](../as-built/sources.md#the-process-that-reads-a-document)) |
| `python -m jess sandbox-probe` | what a run in the [sandbox](../as-built/sandbox.md) could reach, tried from inside runs, as JSON: exits 1 when a rule doesn't hold. `jess doctor --security` reads it |
| `python -m jess routes` | the API's routes under `/api` as JSON, with whether each is public: `jess doctor --security` reads it |

In the image, the API also serves the built web app at every address no route answers, except under `/api`, where every
new route goes (`jess/api/web_app.py`, `web.dist`; the [front-end guide](frontend.md#addresses)). Neither `api` nor
`worker` runs the migrations: they are a step of their own, before the app starts (§1.11). `python -m jess` sets the
umask to `002` before anything else, so files Jess writes are group-readable and group-writable (§1.14).

### The parts of `jess/`

| Part | Where |
| --- | --- |
| the API | `jess/api/` |
| the worker | `jess/worker/` |
| the job queue | `jess/jobs/` |
| the [command layer](commands.md#commands) | `jess/commands/` |
| the [tools](agent-runs.md) of its agents | `jess/tools/` |
| the [providers](secrets-and-providers.md#providers) of your accounts | `jess/providers/` |
| calling models | [`jess/ai/`](calling-models.md) |
| the [loop of its agents](agent-runs.md) | `jess/agents/` |
| [searching and reading the web](../as-built/web-research.md) | `jess/web/` |
| doing [one approved thing on a website](../as-built/website-actions.md) in a browser | `jess/browser/`, behind one interface |
| the [chat](../as-built/chat.md) | `jess/chat/` |
| what [other people's words](../as-built/outside-words.md) go through before a model | `jess/outside/`, which never imports `jess/tools/` |
| reading [files made by someone else](../as-built/sources.md#the-process-that-reads-a-document) in a process that can reach nothing | `jess/parsing/` |
| running a program in the [sandbox](../as-built/sandbox.md) | `jess/sandbox/` |
| checking the [script library](scripts.md) and installing its packages | `jess/library/`, with what a new instance starts with in `seed/` |
| signing in: passkeys, setup codes, devices | `jess/access/` |
| the [data repository](#the-data-repository) | `jess/data_repo.py` |
| the [solver](../as-built/scheduling.md#the-solver) | `jess/solver/`, pure: it imports nothing else of Jess |
| the user's theme files | `jess/theme.py`, its `theme.json` in `jess/theme_json.py` |
| the assistant's name from the theme | `jess/assistant.py` |
| the database | `jess/db/` |
| the migrations | `jess/migrations/` |

### The parts of `shared/`

- settings, logging, request IDs and the event loop;
- what `jess` and `secrets` say to each other:
  - `shared/secrets_contract.py`
  - `shared/forward_contract.py`
  - `shared/sign_in_contract.py`
  - `shared/calendar_contract.py`
  - `shared/mail_contract.py`
  - `shared/heartbeat_contract.py`
  - `shared/approval_contract.py`
  - `shared/effect_contract.py`
  - `shared/stream_contract.py`
  - `shared/models_contract.py`
  - `shared/push_contract.py`
  - `shared/home_contract.py`
- what `jess` and `sandbox` do (`shared/sandbox_frames.py`);
- the local backups' files (`shared/backups.py`).

### The commands of `secrets`

`python -m jess secrets` alone runs the service ([Secrets](secrets-and-providers.md#secrets)). With a word after it:

| Word | Runs |
| --- | --- |
| `create-key` | its key's one-shot step |
| `recovery-kit` | the recovery kit, for `jess recovery-kit` |
| `rotate-key` | a new key, for `jess rotate-key` |
| `new-vault` | a new vault, for `jess new-vault` |
| `fetch` | backups back from the bucket, for `jess go-back`, `jess restore` and its monthly test |
| `write-rules` | the calendar write rules, tried for `jess doctor --security` |
| `mail-rules` | the rules for mail, and what allows an effect, tried for `jess doctor --security` |
| `drive-rules` | the rules for Drive, tried for `jess doctor --security` |
| `create-egress-keys` | the one-shot step of the [sandbox proxy's keys](../as-built/egress.md#keys-of-the-proxy) |
| `egress-rules` | the rules for what a run may reach, tried for `jess doctor --security` |
| `push-rules` | the rules for [notifications](../as-built/notifications.md), tried for `jess doctor --security` |
| `healthcheck` | its health check |

## Settings

- Typed in `shared/core/config.py` (what every app needs) and `jess/settings.py` (Jess's own sections). Every section is
  a `Section`: frozen, and an unknown key is an error.
- Values come from environment variables first, then `.env`, then the YAML file that `CONFIG_YAML_PATH` names:
  `jess/config/config.local.yaml` in development, `config.prod.yaml` in the image (`config.prod.migrate.yaml` for the
  migrations' step), `tests/config.yaml` in tests. In production the database passwords are mounted secret files that
  these configs reference, never environment variables ([deploy/compose.yaml](../../deploy/compose.yaml)). A nested key
  is overridden with `__`: `DATABASE__URL` sets `database.url`.
- In YAML, `${NAME}` is the environment variable `NAME`, or the content of the file at path `NAME` (a mounted secret).
- A missing, misspelled or mistyped setting stops the process at startup. Secrets are `SecretStr`, so they never show in
  a `repr`, a log or a validation error.
- A new setting ships in its safe position: the default is the one that holds if nobody touches it.

## The data repository

The data folder is one git repository (§1.13), and `jess.data_repo` alone runs git in it, with
`jess/data_files.py` for the files of projects and `jess/data_lfs.py` for the large ones.

- Only the commands of `jess/commands/brain/` write the pages of `brain/` ([as built](../as-built/brain.md)), those of
  `jess/commands/writing/` the page of `writing/` ([as built](../as-built/writing.md)), those of
  `jess/commands/library/` the script library in `skills/` ([as built](../as-built/scripts.md)), and those of
  `jess/commands/skills/` the skills in `skills/prose/` ([as built](../as-built/skills.md)).
- Only the place in Jess (`jess/commands/project_files/in_jess.py`) writes in `files/`: everything else goes through the
  commands beside it ([as built](../as-built/project-files.md)).
- Code that writes other files under `skills/` or `theme/` then commits them, in a thread, as every call here
  blocks:

```python
await asyncio.to_thread(DataRepo(root).commit, Area.SKILL, "add triage")  # "skill: add triage"
```

- A commit takes everything that changed in the area's folder; `within=("draft", "live")` limits it to those paths of
  the folder. With nothing changed there is no commit, and it returns `False`.
- `save()`, `go_back(at)`, `return_to(commit)`, `write_bundle(path)` and `restore(bundle)` work on the whole repository
  ([as built](../as-built/backend.md#data-repository)). `committed(area)`, `content(blob)`,
  `content_at(commit, area, path)` and `history(area, path, limit)` read what the commits hold; `blob_id(content)` is
  the id git gives a content.
- A git command that fails raises `DataRepoError`: put back what the caller changed, or let it fail; never ignore it.

## Health

- `GET /health`: the process is alive, and which build it is: `{"status": "ok", "version": …, "commit": …}`. It never
  touches the database. The image sets the version and commit from its build (`APP_VERSION` and `APP_COMMIT`, see
  [releasing](releasing.md)); elsewhere they come from the config file, and the commit is `unknown`.
- `GET /ready`: 200 when the database answers and the worker ticked recently, 503 otherwise. The body reports each
  separately:
  `{"database": "ok" | "unavailable", "worker": "ok" | "stale" | "unknown", "seconds_since_worker_tick": …}`. It answers
  within 2 seconds, even when the database hangs.

## Event loop and Windows

psycopg's async mode doesn't support Windows' default event loop. Every process runs on the selector loop, on every OS
(`shared/core/event_loop.py`): uvicorn through its `loop` option, the worker through `shared.core.event_loop.run`, and
async tests through the `pytest_asyncio_loop_factories` hook in `tests/conftest.py`. Code that starts its own loop uses
`shared.core.event_loop.run`, never `asyncio.run` alone. Starlette's synchronous `TestClient` runs its own loop: tests
that reach the database use `httpx2.AsyncClient` with `ASGITransport` instead.

## Logging

- structlog, configured by `shared.core.logging.configure_logging`: a colored console in `local`, JSON lines elsewhere.
  Get a logger with `get_logger()`; pass values as keywords, never in the message.
- Each request has an ID (`X-Request-ID`), on every log line of the request. Headers, query parameters and JSON keys
  that look like secrets are masked by name (`shared/core/log_masking.py`); a secret under an ordinary name is not, so
  never log one. A route whose query or body is private, such as a search typed letter by letter, is declared
  `@unlogged`, under its route decorator (`jess/api/guard.py`).

## Models, secrets and providers

How code calls a model, and what it is charged to: [Calling a model](calling-models.md). How code uses a secret, reaches
Google and talks to the providers of your accounts: [Secrets and providers](secrets-and-providers.md).

## Tests

Which tests to write, how they run and the fixtures they share: [testing.md](testing.md).
