# Backend conventions

How the Python side of Jess is laid out and written: the API, the worker and the host tools. The target design is in the [technical spec](../spec/technical/01-backbone.md) (§1.8, §1.11, §1.14, §1.17) and its [data principles](../spec/technical/02-data.md) (§2.1); this guide is how the code follows it.

## Package layout

| Folder | What it is | May import |
| --- | --- | --- |
| `jess/` | The app: the API (`jess/api/`), the worker (`jess/worker/`), the job queue (`jess/jobs/`), the database (`jess/db/`) and the migrations (`jess/migrations/`). | `shared` |
| `shared/` | The library under the app: settings, logging, request IDs, the event loop. | nothing of Jess |
| `host/` | The host tools, an independent package (`jess-host`, module `jess_host`) with the `jess` command. Linux only. | nothing of Jess |

import-linter enforces the last column (`[tool.importlinter]` in `pyproject.toml`); CI runs it. Each later container (`secrets`, `brain`…) gets its own top-level folder, and its own contract that it never imports `jess`.

The API and the worker are two processes of one image (`jess/Dockerfile`), started by `python -m jess`:

| Command | Runs |
| --- | --- |
| `python -m jess api [--reload]` | the API, served by uvicorn |
| `python -m jess worker` | the job worker, and its tick |
| `python -m jess migrate <alembic command>` | the migrations, as the owner account |
| `python -m jess healthcheck api\|worker` | the container's health check: exit 0 when healthy |

In the image, the API also serves the built web app at every address no route answers, except under `/api`, where every new route goes (`jess/api/web_app.py`, `web.dist`; the [front-end guide](frontend.md), Addresses).

Neither `api` nor `worker` runs the migrations: they are a step of their own, before the app starts (§1.11). `python -m jess` sets the umask to `002` before anything else, so files Jess writes are group-readable and group-writable (§1.14).

## Settings

- Typed in `shared/core/config.py` (what every app needs) and `jess/settings.py` (Jess's own sections). Every section is a `Section`: frozen, and an unknown key is an error.
- Values come from environment variables first, then `.env`, then the YAML file that `CONFIG_YAML_PATH` names: `jess/config/config.local.yaml` in development, `config.prod.yaml` in the image (`config.prod.migrate.yaml` for the migrations' step), `tests/config.yaml` in tests. In production the database passwords are mounted secret files that these configs reference, never environment variables ([deploy/compose.yaml](../../deploy/compose.yaml)). A nested key is overridden with `__`: `DATABASE__URL` sets `database.url`.
- In YAML, `${NAME}` is the environment variable `NAME`, or the content of the file at path `NAME` (a mounted secret).
- A missing, misspelled or mistyped setting stops the process at startup. Secrets are `SecretStr`, so they never show in a `repr`, a log or a validation error.
- A new setting ships in its safe position: the default is the one that holds if nobody touches it.

## Database accounts

Two PostgreSQL accounts per instance (§1.11, §2.1):

| Account | Used by | Can |
| --- | --- | --- |
| `jess_owner` | `python -m jess migrate` only (`database.owner_url`) | owns the database, its schema and every table |
| `jess_app` | the API and the worker (`database.url`) | read and write rows; create, alter or drop nothing, not even a temporary table |

Both exist before the first migration: [dev/postgres/10-roles.sql](../../dev/postgres/10-roles.sql) creates them with development passwords, and [20-database.sql](../../dev/postgres/20-database.sql) the `jess` database owned by `jess_owner`. The first migration then revokes everything `PUBLIC` had, and grants `jess_app` the rows of every table the owner creates from then on (`ALTER DEFAULT PRIVILEGES`). Row-level security on `jess_app` comes with the `users` table, in M1.

## Sessions and transactions

One transaction per unit of work: a request or a job. It commits when the work ends and rolls back when it raises, so a failed request or job leaves none of its writes and none of the jobs it queued.

- **Routes** take a `Session` (`jess/api/dependencies.py`). FastAPI opens the transaction before the route and ends it when the route returns, before the response is sent: a client never sees a success whose commit failed. Raising, `HTTPException` included, rolls it back. Never call `commit()` or `rollback()` in a route.
- **Jobs** get their session as their first argument (below).
- **Elsewhere** (the tick, a script): `async with database.transaction() as session:`, from `jess.db.database.Database`.
- Every transaction is under the [update pause](#update-pause). Only the worker's tick and the admin API's own state pass `transaction(ignore_pause=True)`: never add another.
- Sessions are SQLAlchemy 2 `AsyncSession`s on psycopg 3, the only driver. A URL may name any driver: `sqlalchemy_url` and `libpq_url` set the one each library needs. Objects stay usable after the commit (`expire_on_commit=False`).
- Models are in `jess/db/models.py`, with fixed constraint names. Ids, times and `user_id` follow §2.1: UUIDv7, `timestamptz` in UTC, `user_id` on every row of user data. System tables (such as `worker_ticks`) belong to the instance and have no `user_id`.

## Migrations

- Alembic, in `jess/migrations/`, configured in code (`jess/migrate.py`): there is no `alembic.ini`. Run `python -m jess migrate upgrade head`, or any Alembic command after `migrate`.
- Revisions are numbered: `uv run python -m jess migrate revision --rev-id 0002 -m "add items"` writes `jess/migrations/versions/0002_add_items.py`. Write them by hand, or start from `--autogenerate` and read what it wrote.
- Every revision has a working `downgrade`. `tests/test_migrations.py` applies all of them, rolls them back and checks the database is exactly as before (tables, types, routines, privileges), then applies them again; and it checks the models match the migrated schema.
- Until first use (the plan, First use), migrations may be rewritten or squashed; from then on, a released migration is never edited. From 1.0, migrations are expand/contract, so the previous image runs on the migrated database (§1.10, D42).
- procrastinate's schema is copied into `jess/migrations/sql/` at the version the first migration installed. Upgrading procrastinate means a new revision that runs the files of its `sql/migrations/` added since that version.
- SQL with several statements runs on the driver connection (`_run_sql_script` in `0001`), so neither SQLAlchemy nor psycopg reads `:name` or `%` in it.

## Jobs

Background work goes through procrastinate's queue, in Jess's database (`jess/jobs/`).

```python
from jess.jobs import defer, job


@job(name="items.summarise")
async def summarise(session: AsyncSession, item_id: str) -> None: ...  # runs in its own transaction


@router.post("/items/{item_id}/summary")
async def ask_summary(session: Session, item_id: str) -> None:
    ...  # write what the job needs
    await defer(session, summarise, item_id=item_id)  # queued in this request's transaction
```

- `defer(session, task, **kwargs)` is the one way to queue a job. It queues on the session's own connection, so the job exists only if that transaction commits: the job and the data it needs commit together (§1.11). Arguments are keywords and stored as JSON.
- A job's name is what the queue stores: never rename it, or jobs already queued under the old name fail.
- A job runs in its own transaction, given as its first argument. When it raises, its writes and the jobs it queued are rolled back and the job is marked failed.
- Waiting never holds a worker: a job that needs an answer stores its state and ends (§1.8).
- The worker writes a tick to `worker_ticks` every `worker.tick_interval_seconds`. `/ready` reports the worker as stale once the last tick is older than `worker.stale_after_seconds`.

## Update pause

The host updater pauses Jess around an update (§1.10, D40), through the admin API (`jess/api/admin.py`). The state is one row of `update_pause`, so it survives restarts, and only the updater changes it: Jess never lifts it itself, at startup neither.

| State | Set by | Jobs | Writes |
| --- | --- | --- | --- |
| `none` | `POST /admin/resume` | run | accepted |
| `draining` | `POST /admin/drain` (never loosens `read_only`) | running ones finish, none starts, queued ones wait | accepted |
| `read_only` | `POST /admin/read-only` | none starts | refused: `503`, `{"error": "updating"}` |

- **One place each.** The worker's job fetch (`PausableJobManager` in `jess/jobs/queue.py`) finds no job while paused. `Database.transaction()` makes every transaction read-only while Jess is, so PostgreSQL refuses any write, from a route, a job or a job it queues, and the write raises `JessIsUpdatingError`, which the API answers with the `503`. A new route or job needs nothing of its own.
- **Exact switches.** Each fetch and each transaction holds an advisory lock shared; a change that tightens the pause takes it exclusively, so it waits for those under way, and everything after it sees the new state (`jess/db/pause.py`).
- **Interrupting.** `POST /admin/interrupt`, only while paused, asks the worker to cancel each running job: its transaction rolls back and it ends `aborted`, which is Jess's "interrupted"; procrastinate never runs it again.
- `GET /admin/drain-status` gives the state and how many jobs are running.

## Health

- `GET /health`: the process is alive, and which build it is: `{"status": "ok", "version": …, "commit": …}`. It never touches the database. The image sets the version and commit from its build (`APP_VERSION` and `APP_COMMIT`, see [releasing](releasing.md)); elsewhere they come from the config file, and the commit is `unknown`.
- `GET /ready`: 200 when the database answers and the worker ticked recently, 503 otherwise. The body reports each separately: `{"database": "ok" | "unavailable", "worker": "ok" | "stale" | "unknown", "seconds_since_worker_tick": …}`. It answers within 2 seconds, even when the database hangs.

## Event loop and Windows

psycopg's async mode doesn't support Windows' default event loop. Every process runs on the selector loop, on every OS (`shared/core/event_loop.py`): uvicorn through its `loop` option, the worker through `shared.core.event_loop.run`, and async tests through the `pytest_asyncio_loop_factories` hook in `tests/conftest.py`. Code that starts its own loop uses `shared.core.event_loop.run`, never `asyncio.run` alone. Starlette's synchronous `TestClient` runs its own loop: tests that reach the database use `httpx2.AsyncClient` with `ASGITransport` instead.

## Logging

- structlog, configured by `shared.core.logging.configure_logging`: a colored console in `local`, JSON lines elsewhere. Get a logger with `get_logger()`; pass values as keywords, never in the message.
- Each request has an ID (`X-Request-ID`), on every log line of the request. Headers, query parameters and JSON keys that look like secrets are masked by name (`shared/core/log_masking.py`); a secret under an ordinary name is not, so never log one.

## Tests

- pytest, with pytest-asyncio (`asyncio_mode = "auto"`), pytest-randomly (random order every run) and a 60-second timeout per test.
- Database tests run on a real PostgreSQL, never a mock: each gets a new database (`empty_database`, or `migrated_database` at the latest revision), dropped after it. `settings` and `database` give the app account's view of it, as the API and the worker have it.
- The server is a throwaway one the tests start from the installed PostgreSQL binaries (`pg_ctl`, found through `pg_config`, `PATH` or the Windows install folder), so no Docker is needed. With `JESS_TEST_DATABASE_URL` set to a superuser URL, the tests use that server instead, such as the one of `compose.dev.yaml` (`postgresql://postgres:postgres@localhost:5432/postgres`); CI does this with a PostgreSQL 18 service.
- The worker is tested for real: `run_worker(settings, wait=False, install_signal_handlers=False)` runs the jobs already queued, then returns.
- The quality gates of [AGENTS.md](../../AGENTS.md) apply: anything the security model depends on has a security test, such as the app account's refused statements in `tests/test_migrations.py`.
